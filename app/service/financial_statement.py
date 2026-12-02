
# app/services/financial_statement.py

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.accounting import (
    Account,
    JournalEntry,
    JournalLine,
)
from app.service.trial_balance import (
    TrialBalance,
    TrialBalanceError,
    TrialBalanceRow,
    verify_trial_balance,
)
from datetime import date

ZERO = Decimal("0.0000")

VALID_ACCOUNT_TYPES = {
    "asset",
    "liability",
    "equity",
    "revenue",
    "expense",
}


class FinancialStatementError(ValueError):
    """Raised when financial statements cannot be generated."""


@dataclass(frozen=True)
class StatementLine:
    """One account or calculated item shown on a financial statement."""

    account_id: UUID | None
    account_code: str
    account_name: str
    account_type: str
    amount: Decimal


@dataclass(frozen=True)
class IncomeStatement:
    """Income and expenses for a reporting period."""

    organization_id: UUID
    period_id: UUID
    period_start: date
    period_end: date

    revenue_lines: tuple[StatementLine, ...]
    expense_lines: tuple[StatementLine, ...]

    total_revenue: Decimal
    total_expenses: Decimal
    net_income: Decimal


@dataclass(frozen=True)
class StatementOfFinancialPosition:
    """Assets, liabilities, and equity at the reporting period end."""

    organization_id: UUID
    period_id: UUID
    as_of_date: date

    asset_lines: tuple[StatementLine, ...]
    liability_lines: tuple[StatementLine, ...]
    equity_lines: tuple[StatementLine, ...]

    total_assets: Decimal
    total_liabilities: Decimal
    total_equity: Decimal
    total_liabilities_and_equity: Decimal

    difference: Decimal
    is_balanced: bool

@dataclass(frozen=True)
class CashFlowLine:
    """Cash flow attributed to one non-cash account."""

    account_id: UUID
    account_code: str
    account_name: str
    category: str
    amount: Decimal


@dataclass(frozen=True)
class CashFlowStatement:
    """Cash movements classified by operating, investing and financing."""

    organization_id: UUID
    period_id: UUID
    period_start: date
    period_end: date

    operating_cash_flow: Decimal
    investing_cash_flow: Decimal
    financing_cash_flow: Decimal
    unclassified_cash_flow: Decimal

    net_change_in_cash: Decimal
    opening_cash_balance: Decimal
    closing_cash_balance: Decimal

    lines: tuple[CashFlowLine, ...]
    unclassified_entries: tuple[str, ...]

    is_reconciled: bool

@dataclass(frozen=True)
class FinancialStatements:
    """The financial statements generated from accounting records."""

    income_statement: IncomeStatement
    statement_of_financial_position: StatementOfFinancialPosition
    cash_flow_statement: CashFlowStatement | None = None

def _include_line(
    amount: Decimal,
    include_zero_balances: bool,
) -> bool:
    """Decide whether a zero-value account should appear on a statement."""

    return include_zero_balances or amount != ZERO


def _make_line(
    row: TrialBalanceRow,
    amount: Decimal,
) -> StatementLine:
    """Convert a Trial Balance row into a statement line."""

    return StatementLine(
        account_id=row.account_id,
        account_code=row.account_code,
        account_name=row.account_name,
        account_type=row.account_type,
        amount=amount,
    )


def _validate_trial_balance(
    trial_balance: TrialBalance,
) -> None:
    """Check Trial Balance totals and supported account classifications."""

    try:
        verify_trial_balance(trial_balance)
    except TrialBalanceError as exc:
        raise FinancialStatementError(
            "Cannot generate financial statements because "
            "the Trial Balance is not balanced."
        ) from exc

    # Independently check that the totals match the actual rows.
    row_debits = sum(
        (row.closing_debit for row in trial_balance.rows),
        ZERO,
    )
    row_credits = sum(
        (row.closing_credit for row in trial_balance.rows),
        ZERO,
    )

    if (
        row_debits != trial_balance.total_debits
        or row_credits != trial_balance.total_credits
    ):
        raise FinancialStatementError(
            "The Trial Balance totals do not match its account rows."
        )

    if row_debits != row_credits:
        raise FinancialStatementError(
            "The account rows do not form a balanced Trial Balance."
        )

    for row in trial_balance.rows:
        if row.account_type not in VALID_ACCOUNT_TYPES:
            raise FinancialStatementError(
                f"Account {row.account_code} has unsupported "
                f"account type: {row.account_type!r}."
            )

def build_cash_flow_statement(
    session: Session,
    *,
    organization_id: UUID,
    period_id: UUID,
) -> CashFlowStatement:
    """
    Generate a cash flow statement from posted journal entries.

    Cash movements are calculated using debit minus credit
    on cash-equivalent accounts.

    Non-cash counterpart accounts determine the cash-flow
    category using their cash_flow_category field.

    Entries transferring money between cash-equivalent accounts
    are excluded because they do not change total cash.
    """

    # 1. Retrieve the accounting period.
    from app.models.accounting import AccountingPeriod

    period = session.scalar(
        select(AccountingPeriod).where(
            AccountingPeriod.id == period_id,
            AccountingPeriod.organization_id == organization_id,
        )
    )

    if period is None:
        raise FinancialStatementError(
            "The accounting period does not exist "
            "or belongs to another organization."
        )

    # 2. Confirm that the organization has cash-equivalent accounts.
    cash_accounts = session.scalars(
        select(Account).where(
            Account.organization_id == organization_id,
            Account.is_cash_equivalent.is_(True),
        )
    ).all()

    if not cash_accounts:
        raise FinancialStatementError(
            "No cash-equivalent accounts are configured "
            "for this organization."
        )

    cash_account_ids = {
        account.id for account in cash_accounts
    }

    # 3. Retrieve posted journal lines up to period end.
    results = session.execute(
        select(JournalLine, JournalEntry, Account)
        .join(
            JournalEntry,
            JournalEntry.id == JournalLine.entry_id,
        )
        .join(
            Account,
            Account.id == JournalLine.account_id,
        )
        .where(
            JournalEntry.organization_id == organization_id,
            JournalEntry.status == "posted",
            JournalEntry.is_simulated.is_(False),
            JournalEntry.entry_date <= period.end_date,
            JournalLine.organization_id == organization_id,
            Account.organization_id == organization_id,
        )
        .order_by(
            JournalEntry.entry_date,
            JournalEntry.reference,
            JournalLine.line_no,
        )
    ).all()

    # 4. Calculate opening cash and closing cash.
    opening_cash = ZERO
    period_cash_movement = ZERO

    for line, entry, account in results:

        if account.id not in cash_account_ids:
            continue

        movement = line.debit - line.credit

        if entry.entry_date < period.start_date:
            opening_cash += movement
        else:
            period_cash_movement += movement

    closing_cash = opening_cash + period_cash_movement

    # 5. Group journal lines by entry.
    entries: dict[UUID, list[tuple]] = {}

    for line, entry, account in results:
        if period.start_date <= entry.entry_date <= period.end_date:
            entries.setdefault(entry.id, []).append(
                (line, entry, account)
            )

    # 6. Initialize category totals.
    category_totals = {
        "operating": ZERO,
        "investing": ZERO,
        "financing": ZERO,
    }

    unclassified_cash_flow = ZERO

    account_totals: dict[
        tuple[UUID, str],
        tuple[str, str, Decimal],
    ] = {}

    unclassified_entries: list[str] = []

    # 7. Analyze each journal entry.
    for entry_id, entry_lines in entries.items():

        cash_movement = ZERO
        counterpart_lines = []

        entry_reference = entry_lines[0][1].reference

        for line, entry, account in entry_lines:

            if account.id in cash_account_ids:
                cash_movement += line.debit - line.credit

            else:
                counterpart_lines.append((line, account))

        # Internal transfer between cash-equivalent accounts.
        if cash_movement == ZERO:
            continue

        # A balanced journal entry must have equal and opposite
        # movements between cash and non-cash accounts.
        counterpart_movement = sum(
            (
                line.credit - line.debit
                for line, account in counterpart_lines
            ),
            ZERO,
        )

        if counterpart_movement != cash_movement:
            raise FinancialStatementError(
                f"Journal entry {entry_reference} has inconsistent "
                "cash and counterpart movements."
            )

        entry_has_unclassified = False

        for line, account in counterpart_lines:

            amount = line.credit - line.debit

            if amount == ZERO:
                continue

            category = account.cash_flow_category

            if category not in category_totals:
                unclassified_cash_flow += amount
                entry_has_unclassified = True
                continue

            category_totals[category] += amount

            key = (account.id, category)

            if key not in account_totals:
                account_totals[key] = (
                    account.code,
                    account.name,
                    ZERO,
                )

            code, name, previous_amount = account_totals[key]

            account_totals[key] = (
                code,
                name,
                previous_amount + amount,
            )

        if entry_has_unclassified:
            unclassified_entries.append(entry_reference)

    # 8. Calculate total cash movement.
    net_change_in_cash = (
        category_totals["operating"]
        + category_totals["investing"]
        + category_totals["financing"]
        + unclassified_cash_flow
    )

    # 9. Verify reconciliation.
    is_reconciled = (
        net_change_in_cash == period_cash_movement
        and closing_cash == opening_cash + net_change_in_cash
    )

    # 10. Create account-level cash flow lines.
    statement_lines = tuple(
        CashFlowLine(
            account_id=account_id,
            account_code=code,
            account_name=name,
            category=category,
            amount=amount,
        )
        for (account_id, category), (code, name, amount)
        in sorted(
            account_totals.items(),
            key=lambda item: (item[0][1], item[1][0]),
        )
    )

    return CashFlowStatement(
        organization_id=organization_id,
        period_id=period_id,
        period_start=period.start_date,
        period_end=period.end_date,
        operating_cash_flow=category_totals["operating"],
        investing_cash_flow=category_totals["investing"],
        financing_cash_flow=category_totals["financing"],
        unclassified_cash_flow=unclassified_cash_flow,
        net_change_in_cash=net_change_in_cash,
        opening_cash_balance=opening_cash,
        closing_cash_balance=closing_cash,
        lines=statement_lines,
        unclassified_entries=tuple(sorted(set(unclassified_entries))),
        is_reconciled=is_reconciled,
    )


def build_income_statement(
    trial_balance: TrialBalance,
    *,
    include_zero_balances: bool = False,
) -> IncomeStatement:
    """
    Generate an Income Statement from activity in the selected period.

    Revenue is calculated as period credits minus period debits.
    Expenses are calculated as period debits minus period credits.
    """

    revenue_lines: list[StatementLine] = []
    expense_lines: list[StatementLine] = []

    total_revenue = ZERO
    total_expenses = ZERO

    for row in trial_balance.rows:

        if row.account_type == "revenue":
            # Revenue normally increases with a credit.
            amount = row.period_credit - row.period_debit

            total_revenue += amount

            if _include_line(amount, include_zero_balances):
                revenue_lines.append(_make_line(row, amount))

        elif row.account_type == "expense":
            # Expenses normally increase with a debit.
            amount = row.period_debit - row.period_credit

            total_expenses += amount

            if _include_line(amount, include_zero_balances):
                expense_lines.append(_make_line(row, amount))

    net_income = total_revenue - total_expenses

    return IncomeStatement(
        organization_id=trial_balance.organization_id,
        period_id=trial_balance.period_id,
        period_start=trial_balance.period_start,
        period_end=trial_balance.period_end,
        revenue_lines=tuple(revenue_lines),
        expense_lines=tuple(expense_lines),
        total_revenue=total_revenue,
        total_expenses=total_expenses,
        net_income=net_income,
    )


def build_statement_of_financial_position(
    trial_balance: TrialBalance,
    *,
    include_zero_balances: bool = False,
) -> StatementOfFinancialPosition:
    """
    Generate a Statement of Financial Position as of period end.

    Assets normally have debit balances.
    Liabilities and equity normally have credit balances.

    Any revenue or expense balances not yet closed into equity are
    included as accumulated unclosed earnings, preventing those
    balances from being omitted from the accounting equation.
    """

    asset_lines: list[StatementLine] = []
    liability_lines: list[StatementLine] = []
    equity_lines: list[StatementLine] = []

    total_assets = ZERO
    total_liabilities = ZERO
    total_equity = ZERO

    # Profit or loss still sitting in revenue and expense accounts.
    # These are closing balances, not just activity for this period.
    unclosed_revenue = ZERO
    unclosed_expenses = ZERO

    for row in trial_balance.rows:

        if row.account_type == "asset":
            # Debit-positive balance. A credit-balance contra-asset
            # appears as a negative amount.
            amount = row.closing_debit - row.closing_credit

            total_assets += amount

            if _include_line(amount, include_zero_balances):
                asset_lines.append(_make_line(row, amount))

        elif row.account_type == "liability":
            # Credit-positive balance.
            amount = row.closing_credit - row.closing_debit

            total_liabilities += amount

            if _include_line(amount, include_zero_balances):
                liability_lines.append(_make_line(row, amount))

        elif row.account_type == "equity":
            # Credit-positive balance.
            amount = row.closing_credit - row.closing_debit

            total_equity += amount

            if _include_line(amount, include_zero_balances):
                equity_lines.append(_make_line(row, amount))

        elif row.account_type == "revenue":
            unclosed_revenue += (
                row.closing_credit - row.closing_debit
            )

        elif row.account_type == "expense":
            unclosed_expenses += (
                row.closing_debit - row.closing_credit
            )

    # If revenue and expenses have not been closed into equity,
    # their net balance must still be reflected in the accounting
    # equation. If closing entries already transferred these balances
    # into equity, this amount should be zero.
    unclosed_earnings = unclosed_revenue - unclosed_expenses

    if _include_line(unclosed_earnings, include_zero_balances):
        equity_lines.append(
            StatementLine(
                account_id=None,
                account_code="UNCL-EARN",
                account_name="Accumulated Unclosed Earnings",
                account_type="equity",
                amount=unclosed_earnings,
            )
        )

    total_equity += unclosed_earnings

    total_liabilities_and_equity = (
        total_liabilities + total_equity
    )

    difference = total_assets - total_liabilities_and_equity

    return StatementOfFinancialPosition(
        organization_id=trial_balance.organization_id,
        period_id=trial_balance.period_id,
        as_of_date=trial_balance.period_end,
        asset_lines=tuple(asset_lines),
        liability_lines=tuple(liability_lines),
        equity_lines=tuple(equity_lines),
        total_assets=total_assets,
        total_liabilities=total_liabilities,
        total_equity=total_equity,
        total_liabilities_and_equity=total_liabilities_and_equity,
        difference=difference,
        is_balanced=(difference == ZERO),
    )


def build_financial_statements(
    trial_balance: TrialBalance,
    *,
    session: Session | None = None,
    include_zero_balances: bool = False,
) -> FinancialStatements:
    """
    Generate financial statements from a Trial Balance.

    If a database session is supplied, also generate the
    Cash Flow Statement from posted journal entries.
    """

    _validate_trial_balance(trial_balance)

    income_statement = build_income_statement(
        trial_balance,
        include_zero_balances=include_zero_balances,
    )

    statement_of_financial_position = (
        build_statement_of_financial_position(
            trial_balance,
            include_zero_balances=include_zero_balances,
        )
    )

    cash_flow_statement = None

    if session is not None:
        cash_flow_statement = build_cash_flow_statement(
            session,
            organization_id=trial_balance.organization_id,
            period_id=trial_balance.period_id,
        )

    return FinancialStatements(
        income_statement=income_statement,
        statement_of_financial_position=statement_of_financial_position,
        cash_flow_statement=cash_flow_statement,
    )