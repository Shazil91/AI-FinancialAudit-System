
# app/services/ledger.py

from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.accounting import (
    Account,
    AccountingPeriod,
    JournalEntry,
    JournalLine,
)


ZERO = Decimal("0.0000")
MONEY_QUANTUM = Decimal("0.0001")


class LedgerError(ValueError):
    """Raised when an accounting operation violates a ledger rule."""


def _to_money(value: object) -> Decimal:
    """
    Convert a value to Decimal without using binary floating-point arithmetic.

    The database stores monetary amounts to four decimal places.
    """
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise LedgerError(f"Invalid monetary amount: {value!r}") from exc

    if not amount.is_finite():
        raise LedgerError("Monetary amounts must be finite numbers.")

    rounded = amount.quantize(MONEY_QUANTUM)

    if amount != rounded:
        raise LedgerError(
            f"Amount {amount} has more than four decimal places."
        )

    if rounded < ZERO:
        raise LedgerError("Debit and credit amounts cannot be negative.")

    return rounded


def _get_period(
    session: Session,
    *,
    organization_id: UUID,
    period_id: UUID,
) -> AccountingPeriod:
    """Get a reporting period that belongs to the requested organization."""
    period = session.scalar(
        select(AccountingPeriod)
        .where(
            AccountingPeriod.id == period_id,
            AccountingPeriod.organization_id == organization_id,
        )
        .with_for_update()
    )

    if period is None:
        raise LedgerError(
            "The accounting period does not exist or belongs to another organization."
        )

    if period.is_closed:
        raise LedgerError("The accounting period is closed.")

    return period


def _validate_entry_date(
    entry_date: date,
    period: AccountingPeriod,
) -> None:
    if not period.start_date <= entry_date <= period.end_date:
        raise LedgerError(
            "The journal entry date must fall inside the accounting period."
        )


def _validate_lines(
    session: Session,
    *,
    organization_id: UUID,
    lines: list[dict],
) -> list[dict]:
    """
    Validate line structure, amounts, and account ownership.

    Expected line format:
    {
        "account_id": UUID,
        "debit": "50000.00",
        "credit": "0",
        "description": "Equipment purchase"
    }
    """
    if len(lines) < 2:
        raise LedgerError(
            "A journal entry must contain at least two lines."
        )

    validated_lines = []

    for line_number, item in enumerate(lines, start=1):
        if "account_id" not in item:
            raise LedgerError(
                f"Journal line {line_number} is missing account_id."
            )

        account_id = item["account_id"]

        if not isinstance(account_id, UUID):
            try:
                account_id = UUID(str(account_id))
            except (ValueError, TypeError, AttributeError) as exc:
                raise LedgerError(
                    f"Journal line {line_number} has an invalid account_id."
                ) from exc

        account = session.scalar(
            select(Account).where(
                Account.id == account_id,
                Account.organization_id == organization_id,
            )
        )

        if account is None:
            raise LedgerError(
                f"Account on journal line {line_number} does not belong "
                "to this organization or does not exist."
            )

        if not account.is_active:
            raise LedgerError(
                f"Account '{account.code} - {account.name}' is inactive."
            )

        debit = _to_money(item.get("debit", "0"))
        credit = _to_money(item.get("credit", "0"))

        if (debit > ZERO) == (credit > ZERO):
            raise LedgerError(
                f"Journal line {line_number} must have either a positive "
                "debit or a positive credit, but not both."
            )

        validated_lines.append(
            {
                "account_id": account.id,
                "line_no": line_number,
                "description": item.get("description"),
                "debit": debit,
                "credit": credit,
            }
        )

    return validated_lines


def validate_entry(
    entry: JournalEntry,
) -> tuple[Decimal, Decimal]:
    """Validate the entry's current lines and return debit/credit totals."""
    if len(entry.lines) < 2:
        raise LedgerError(
            "A journal entry must contain at least two lines."
        )

    debit_total = ZERO
    credit_total = ZERO

    for line in entry.lines:
        debit = _to_money(line.debit)
        credit = _to_money(line.credit)

        if (debit > ZERO) == (credit > ZERO):
            raise LedgerError(
                f"Journal line {line.line_no} must have exactly one "
                "positive side."
            )

        debit_total += debit
        credit_total += credit

    if debit_total <= ZERO:
        raise LedgerError("A zero-value journal entry cannot be posted.")

    if debit_total != credit_total:
        raise LedgerError(
            "Journal entry does not balance: "
            f"debits={debit_total}, credits={credit_total}."
        )

    return debit_total, credit_total


def _validate_entry_accounts(
    session: Session,
    *,
    organization_id: UUID,
    entry: JournalEntry,
) -> None:
    """
    Recheck account ownership and active status before posting.

    Account rows are locked until the surrounding transaction completes.
    """
    account_ids = {line.account_id for line in entry.lines}

    if len(account_ids) < 2:
        raise LedgerError(
            "A journal entry must contain at least two valid account lines."
        )

    accounts = session.scalars(
        select(Account)
        .where(
            Account.organization_id == organization_id,
            Account.id.in_(account_ids),
        )
        .order_by(Account.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()

    accounts_by_id = {
        account.id: account
        for account in accounts
    }

    for line in entry.lines:
        account = accounts_by_id.get(line.account_id)

        if account is None:
            raise LedgerError(
                f"Account on journal line {line.line_no} does not belong "
                "to this organization or does not exist."
            )

        if not account.is_active:
            raise LedgerError(
                f"Account '{account.code} - {account.name}' is inactive."
            )


def create_draft_entry(
    session: Session,
    *,
    organization_id: UUID,
    period_id: UUID,
    reference: str,
    entry_date: date,
    description: str,
    lines: list[dict],
    source_document_id: UUID | None = None,
    source_transaction_candidate_id: UUID | None = None,
    is_simulated: bool = False
) -> JournalEntry:
    """
    Create a draft journal entry.

    Does not commit the transaction. The caller controls commit/rollback.
    Draft entries are not included in the official Trial Balance.
    """
    if not reference.strip():
        raise LedgerError("Journal reference cannot be empty.")

    if not description.strip():
        raise LedgerError("Journal description cannot be empty.")

    period = _get_period(
        session,
        organization_id=organization_id,
        period_id=period_id,
    )

    _validate_entry_date(entry_date, period)

    validated_lines = _validate_lines(
        session,
        organization_id=organization_id,
        lines=lines,
    )

    entry = JournalEntry(
        organization_id=organization_id,
        period_id=period.id,
        reference=reference.strip(),
        entry_date=entry_date,
        description=description.strip(),
        status="draft",
        source_document_id=source_document_id,
        source_transaction_candidate_id=source_transaction_candidate_id,
        is_simulated=is_simulated,
    )

    for line_data in validated_lines:
        entry.lines.append(JournalLine(**line_data))

    session.add(entry)
    session.flush()

    return entry


def post_entry(
    session: Session,
    *,
    entry_id: UUID,
) -> JournalEntry:
    """
    Post a draft entry after rechecking its period, accounts and balances.

    Call this inside a database transaction. It does not commit by itself.
    """
    entry = session.scalar(
        select(JournalEntry)
        .where(JournalEntry.id == entry_id)
        .with_for_update()
    )

    if entry is None:
        raise LedgerError("Journal entry not found.")

    if entry.status != "draft":
        raise LedgerError(
            "Only draft journal entries can be posted."
        )

    period = _get_period(
        session,
        organization_id=entry.organization_id,
        period_id=entry.period_id,
    )

    _validate_entry_date(entry.entry_date, period)

    # Revalidate accounts in case any were deactivated after draft creation.
    _validate_entry_accounts(
        session,
        organization_id=entry.organization_id,
        entry=entry,
    )

    debit_total, credit_total = validate_entry(entry)

    if debit_total != credit_total:
        raise LedgerError("Journal entry is not balanced.")

    entry.status = "posted"
    entry.posted_at = datetime.now(timezone.utc)

    session.flush()

    return entry


def create_and_post_entry(
    session: Session,
    **entry_data,
) -> JournalEntry:
    """
    Convenience helper: create and post within the caller's transaction.

    If any step raises an exception, the caller should roll back the
    transaction rather than committing partial work.
    """
    entry = create_draft_entry(session, **entry_data)

    return post_entry(
        session,
        entry_id=entry.id,
    )
