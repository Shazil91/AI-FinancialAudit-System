
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest

from app.models.accounting import (
    Account,
    JournalEntry,
    JournalLine,
)
from app.service.financial_statement import (
    FinancialStatementError,
    build_cash_flow_statement,
)


def create_account(
    session,
    organization_id,
    *,
    code,
    name,
    account_type,
    is_cash_equivalent=False,
    cash_flow_category=None,
):
    account = Account(
        organization_id=organization_id,
        code=code,
        name=name,
        account_type=account_type,
        is_active=True,
        is_cash_equivalent=is_cash_equivalent,
        cash_flow_category=cash_flow_category,
    )
    session.add(account)
    session.flush()
    return account


def create_journal_entry(
    session,
    organization_id,
    period_id,
    *,
    entry_date,
    lines,
):
    """
    Create a posted journal entry.

    lines is a list of:
        (account, debit, credit)
    """

    entry = JournalEntry(
        organization_id=organization_id,
        period_id=period_id,
        reference=f"CF-{uuid4().hex[:12]}",
        entry_date=entry_date,
        description="Cash flow integration test",
        status="posted",
    )

    session.add(entry)
    session.flush()

    journal_lines = []

    for line_no, (account, debit, credit) in enumerate(lines, start=1):
        journal_lines.append(
            JournalLine(
                organization_id=organization_id,
                entry_id=entry.id,
                account_id=account.id,
                line_no=line_no,
                description="Test journal line",
                debit=Decimal(str(debit)),
                credit=Decimal(str(credit)),
            )
        )

    session.add_all(journal_lines)
    session.flush()

    return entry


def test_cash_flow_classifies_operating_investing_and_financing(
    session,
    accounting_setup,
):
    setup = accounting_setup

    organization = setup["organization"]
    period = setup["period"]
    cash = setup["cash"]
    revenue = setup["revenue"]
    expense = setup["expense"]

    revenue.cash_flow_category = "operating"
    expense.cash_flow_category = "operating"

    equipment = create_account(
        session,
        organization.id,
        code="1500",
        name="Equipment",
        account_type="asset",
        cash_flow_category="investing",
    )

    loan = create_account(
        session,
        organization.id,
        code="2000",
        name="Bank Loan",
        account_type="liability",
        cash_flow_category="financing",
    )

    # Operating inflow: cash received from sales.
    create_journal_entry(
        session,
        organization.id,
        period.id,
        entry_date=date(2026, 2, 1),
        lines=[
            (cash, "100", "0"),
            (revenue, "0", "100"),
        ],
    )

    # Operating outflow: office expenses paid.
    create_journal_entry(
        session,
        organization.id,
        period.id,
        entry_date=date(2026, 2, 2),
        lines=[
            (expense, "40", "0"),
            (cash, "0", "40"),
        ],
    )

    # Investing outflow: equipment purchased.
    create_journal_entry(
        session,
        organization.id,
        period.id,
        entry_date=date(2026, 2, 3),
        lines=[
            (equipment, "30", "0"),
            (cash, "0", "30"),
        ],
    )

    # Financing inflow: loan received.
    create_journal_entry(
        session,
        organization.id,
        period.id,
        entry_date=date(2026, 2, 4),
        lines=[
            (cash, "50", "0"),
            (loan, "0", "50"),
        ],
    )

    statement = build_cash_flow_statement(
        session,
        organization_id=organization.id,
        period_id=period.id,
    )

    assert statement.operating_cash_flow == Decimal("60.0000")
    assert statement.investing_cash_flow == Decimal("-30.0000")
    assert statement.financing_cash_flow == Decimal("50.0000")

    assert statement.unclassified_cash_flow == Decimal("0.0000")
    assert statement.net_change_in_cash == Decimal("80.0000")

    assert statement.opening_cash_balance == Decimal("0.0000")
    assert statement.closing_cash_balance == Decimal("80.0000")

    assert statement.is_reconciled is True


def test_cash_flow_calculates_opening_and_closing_cash(
    session,
    accounting_setup,
):
    setup = accounting_setup

    organization = setup["organization"]
    period = setup["period"]
    cash = setup["cash"]
    revenue = setup["revenue"]

    revenue.cash_flow_category = "operating"

    equity = create_account(
        session,
        organization.id,
        code="3000",
        name="Opening Equity",
        account_type="equity",
    )

    # Cash received before the reporting period.
    create_journal_entry(
        session,
        organization.id,
        period.id,
        entry_date=date(2025, 12, 31),
        lines=[
            (cash, "200", "0"),
            (equity, "0", "200"),
        ],
    )

    # Cash received during the reporting period.
    create_journal_entry(
        session,
        organization.id,
        period.id,
        entry_date=date(2026, 3, 1),
        lines=[
            (cash, "25", "0"),
            (revenue, "0", "25"),
        ],
    )

    statement = build_cash_flow_statement(
        session,
        organization_id=organization.id,
        period_id=period.id,
    )

    assert statement.opening_cash_balance == Decimal("200.0000")
    assert statement.net_change_in_cash == Decimal("25.0000")
    assert statement.closing_cash_balance == Decimal("225.0000")
    assert statement.is_reconciled is True


def test_internal_transfer_between_cash_accounts_is_excluded(
    session,
    accounting_setup,
):
    setup = accounting_setup

    organization = setup["organization"]
    period = setup["period"]
    cash = setup["cash"]

    bank = create_account(
        session,
        organization.id,
        code="1010",
        name="Bank Account",
        account_type="asset",
        is_cash_equivalent=True,
    )

    # Money moves from bank to cash, but total cash does not change.
    create_journal_entry(
        session,
        organization.id,
        period.id,
        entry_date=date(2026, 4, 1),
        lines=[
            (cash, "75", "0"),
            (bank, "0", "75"),
        ],
    )

    statement = build_cash_flow_statement(
        session,
        organization_id=organization.id,
        period_id=period.id,
    )

    assert statement.net_change_in_cash == Decimal("0.0000")
    assert statement.operating_cash_flow == Decimal("0.0000")
    assert statement.investing_cash_flow == Decimal("0.0000")
    assert statement.financing_cash_flow == Decimal("0.0000")

    assert statement.closing_cash_balance == Decimal("0.0000")
    assert statement.lines == ()
    assert statement.is_reconciled is True


def test_unclassified_account_is_reported_separately(
    session,
    accounting_setup,
):
    setup = accounting_setup

    organization = setup["organization"]
    period = setup["period"]
    cash = setup["cash"]

    receivable = create_account(
        session,
        organization.id,
        code="1200",
        name="Accounts Receivable",
        account_type="asset",
    )

    entry = create_journal_entry(
        session,
        organization.id,
        period.id,
        entry_date=date(2026, 5, 1),
        lines=[
            (cash, "90", "0"),
            (receivable, "0", "90"),
        ],
    )

    statement = build_cash_flow_statement(
        session,
        organization_id=organization.id,
        period_id=period.id,
    )

    assert statement.unclassified_cash_flow == Decimal("90.0000")
    assert statement.net_change_in_cash == Decimal("90.0000")
    assert statement.closing_cash_balance == Decimal("90.0000")

    assert entry.reference in statement.unclassified_entries
    assert statement.is_reconciled is True


def test_unbalanced_cash_and_counterpart_movements_raise_error(
    session,
    accounting_setup,
):
    setup = accounting_setup

    organization = setup["organization"]
    period = setup["period"]
    cash = setup["cash"]
    revenue = setup["revenue"]

    revenue.cash_flow_category = "operating"

    # Deliberately create an inconsistent journal entry:
    # cash increases by 100, but the counterpart is only 90.
    create_journal_entry(
        session,
        organization.id,
        period.id,
        entry_date=date(2026, 6, 1),
        lines=[
            (cash, "100", "0"),
            (revenue, "0", "90"),
        ],
    )

    with pytest.raises(
        FinancialStatementError,
        match="inconsistent cash and counterpart movements",
    ):
        build_cash_flow_statement(
            session,
            organization_id=organization.id,
            period_id=period.id,
        )
