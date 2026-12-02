
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID
from sqlalchemy import and_, select
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.accounting import Account, JournalEntry, JournalLine


ZERO = Decimal("0.0000")


class GeneralLedgerError(ValueError):
    """Raised when a General Ledger report cannot be generated."""


@dataclass(frozen=True)
class GeneralLedgerRow:
    entry_id: UUID
    entry_date: date
    reference: str | None
    description: str
    line_no: int
    debit: Decimal
    credit: Decimal
    running_balance: Decimal
    balance_side: str


@dataclass(frozen=True)
class GeneralLedger:
    organization_id: UUID
    account_id: UUID
    account_code: str
    account_name: str
    period_start: date
    period_end: date
    opening_balance: Decimal
    rows: tuple[GeneralLedgerRow, ...]
    total_debits: Decimal
    total_credits: Decimal
    closing_balance: Decimal


def _balance_side(balance: Decimal) -> str:
    if balance > ZERO:
        return "debit"
    if balance < ZERO:
        return "credit"
    return "zero"


def build_general_ledger(
    session: Session,
    *,
    organization_id: UUID,
    account_id: UUID,
    start_date: date,
    end_date: date,
) -> GeneralLedger:
    """Build a General Ledger report for one account and date range."""

    if start_date > end_date:
        raise GeneralLedgerError(
            "The start date cannot be after the end date."
        )

    account = session.scalar(
        select(Account).where(
            Account.id == account_id,
            Account.organization_id == organization_id,
        )
    )

    if account is None:
        raise GeneralLedgerError(
            "The account does not exist or belongs to another organization."
        )

    statement = (
        select(JournalLine, JournalEntry)
        .join(
          JournalEntry,
        and_(
          JournalEntry.id == JournalLine.entry_id,
          JournalEntry.organization_id == JournalLine.organization_id,
        ),
        )
        .where(
            JournalLine.account_id == account_id,
            JournalEntry.organization_id == organization_id,
            JournalEntry.status == "posted",
            JournalEntry.is_simulated.is_(False),
            JournalEntry.entry_date <= end_date,
        )
        .order_by(
            JournalEntry.entry_date,
            JournalEntry.created_at,
            JournalEntry.reference,
            JournalLine.line_no,
        )
    )

    results = session.execute(statement).all()

    opening_balance = ZERO
    total_debits = ZERO
    total_credits = ZERO

    # First calculate the opening balance from earlier transactions.
    for line, entry in results:
        if entry.entry_date < start_date:
            opening_balance += line.debit - line.credit

    # Then calculate each transaction's running balance,
    # starting from the opening balance.
    running_balance = opening_balance
    rows = []

    for line, entry in results:
        if entry.entry_date < start_date:
            continue

        total_debits += line.debit
        total_credits += line.credit
        running_balance += line.debit - line.credit

        rows.append(
            GeneralLedgerRow(
                entry_id=entry.id,
                entry_date=entry.entry_date,
                reference=entry.reference,
                description=(
                    line.description
                    or entry.description
                    or ""
                ),
                line_no=line.line_no,
                debit=line.debit,
                credit=line.credit,
                running_balance=running_balance,
                balance_side=_balance_side(running_balance),
            )
        )

    return GeneralLedger(
        organization_id=organization_id,
        account_id=account.id,
        account_code=account.code,
        account_name=account.name,
        period_start=start_date,
        period_end=end_date,
        opening_balance=opening_balance,
        rows=tuple(rows),
        total_debits=total_debits,
        total_credits=total_credits,
        closing_balance=running_balance,
    )
