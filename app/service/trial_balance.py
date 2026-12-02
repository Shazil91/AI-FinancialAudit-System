# app/services/trial_balance.py
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.orm import Session
from app.models.accounting import (
    Account,
    AccountingPeriod,
    JournalEntry,
    JournalLine,
)


ZERO = Decimal("0.0000")


class TrialBalanceError(ValueError):
    """Raised when a Trial Balance cannot be generated or verified."""


@dataclass(frozen=True)
class TrialBalanceRow:
    """The summarized balances for one account."""

    account_id: UUID
    account_code: str
    account_name: str
    account_type: str

    opening_debit: Decimal
    opening_credit: Decimal

    period_debit: Decimal
    period_credit: Decimal

    closing_debit: Decimal
    closing_credit: Decimal


@dataclass(frozen=True)
class TrialBalance:
    """The Trial Balance for one organization and reporting period."""

    organization_id: UUID
    period_id: UUID
    period_start: date
    period_end: date
    rows: tuple[TrialBalanceRow, ...]

    total_debits: Decimal
    total_credits: Decimal
    is_balanced: bool


def build_trial_balance(
    session: Session,
    *,
    organization_id: UUID,
    period_id: UUID,
) -> TrialBalance:
    """
    Build a Trial Balance using posted journal entries only.

    Opening balances:
        Posted entries dated before the reporting period.

    Period activity:
        Posted entries dated inside the reporting period.

    Closing balances:
        Opening balances plus activity through the period end.

    This function does not commit or modify accounting records.
    """

    # 1. Find the requested accounting period.
    period = session.scalar(
        select(AccountingPeriod).where(
            AccountingPeriod.id == period_id,
            AccountingPeriod.organization_id == organization_id,
        )
    )

    if period is None:
        raise TrialBalanceError(
            "The accounting period does not exist "
            "or belongs to another organization."
        )

    period_start = period.start_date
    period_end = period.end_date

    # 2. Retrieve every account, including accounts with zero balances.
    accounts = session.scalars(
        select(Account)
        .where(Account.organization_id == organization_id)
        .order_by(Account.code)
    ).all()

    # 3. Retrieve posted journal lines up to the reporting date.
    posted_lines = session.execute(
        select(JournalLine, JournalEntry)
        .join(
            JournalEntry,
            JournalEntry.id == JournalLine.entry_id,
        )
        .where(
            JournalEntry.organization_id == organization_id,
            JournalEntry.status == "posted",
            JournalEntry.is_simulated.is_(False),
            JournalEntry.entry_date <= period_end,
        )
    ).all()

    # 4. Calculate balances separately for each account.
    balances: dict[UUID, dict[str, Decimal]] = {}

    for account in accounts:
        balances[account.id] = {
            "opening_net": ZERO,
            "period_debit": ZERO,
            "period_credit": ZERO,
        }

    for line, entry in posted_lines:
        # Every line must belong to an account in this organization's chart.
        if line.account_id not in balances:
            raise TrialBalanceError(
                f"Journal line {line.id} references an account "
                "outside this organization's chart of accounts."
            )

        account_balance = balances[line.account_id]

        if entry.entry_date < period_start:
            # Net debit-positive balance before the period begins.
            account_balance["opening_net"] += line.debit - line.credit
        else:
            # Movement inside the selected period.
            account_balance["period_debit"] += line.debit
            account_balance["period_credit"] += line.credit

    # 5. Convert each account's net balance into debit/credit columns.
    rows: list[TrialBalanceRow] = []

    for account in accounts:
        balance = balances[account.id]

        opening_net = balance["opening_net"]
        period_debit = balance["period_debit"]
        period_credit = balance["period_credit"]

        closing_net = (
            opening_net + period_debit - period_credit
        )

        rows.append(
            TrialBalanceRow(
                account_id=account.id,
                account_code=account.code,
                account_name=account.name,
                account_type=account.account_type,
                opening_debit=max(opening_net, ZERO),
                opening_credit=max(-opening_net, ZERO),
                period_debit=period_debit,
                period_credit=period_credit,
                closing_debit=max(closing_net, ZERO),
                closing_credit=max(-closing_net, ZERO),
            )
        )

    # 6. Calculate the closing Trial Balance totals.
    total_debits = sum(
        (row.closing_debit for row in rows),
        ZERO,
    )

    total_credits = sum(
        (row.closing_credit for row in rows),
        ZERO,
    )

    return TrialBalance(
        organization_id=organization_id,
        period_id=period_id,
        period_start=period_start,
        period_end=period_end,
        rows=tuple(rows),
        total_debits=total_debits,
        total_credits=total_credits,
        is_balanced=(total_debits == total_credits),
    )

def verify_trial_balance(
    trial_balance: TrialBalance,
) -> None:
    """
    Verify the arithmetic consistency of a Trial Balance.

    Checks:
    1. Summary totals match the account rows.
    2. Total debits equal total credits.
    3. The is_balanced flag matches the actual totals.

    This does not prove transaction completeness, validity,
    correct classification, or supporting evidence.
    """

    # 1. Calculate debit and credit totals directly from account rows.
    calculated_debits = sum(
        (row.closing_debit for row in trial_balance.rows),
        ZERO,
    )

    calculated_credits = sum(
        (row.closing_credit for row in trial_balance.rows),
        ZERO,
    )

    # 2. Compare calculated totals with stored summary totals.
    if calculated_debits != trial_balance.total_debits:
       raise TrialBalanceError(
        "Trial Balance is not balanced or internally inconsistent: "
        "debit total does not match the sum of account rows."
    )

    if calculated_credits != trial_balance.total_credits:
       raise TrialBalanceError(
        "Trial Balance is not balanced or internally inconsistent: "
        "credit total does not match the sum of account rows."
    )

    # 3. Check whether debits equal credits.
    actually_balanced = calculated_debits == calculated_credits

    if not actually_balanced:
        difference = calculated_debits - calculated_credits

        raise TrialBalanceError(
            "Trial Balance is not balanced. "
            f"Total debits: {calculated_debits}; "
            f"total credits: {calculated_credits}; "
            f"difference: {difference}."
        )

    # 4. Verify the stored balance status.
    if trial_balance.is_balanced != actually_balanced:
        raise TrialBalanceError(
            "Trial Balance is_balanced flag "
            "does not match the calculated totals."
        )
        
