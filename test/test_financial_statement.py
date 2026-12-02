
# tests/test_financial_statement.py

from dataclasses import replace
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest

from app.service.trial_balance import (
    TrialBalance,
    TrialBalanceRow,
)
from app.service.financial_statement import (
    FinancialStatementError,
    build_financial_statements,
)


D = Decimal


def make_row(
    code: str,
    name: str,
    account_type: str,
    *,
    closing_debit: str = "0",
    closing_credit: str = "0",
    period_debit: str = "0",
    period_credit: str = "0",
) -> TrialBalanceRow:
    """Create one sample account row for testing."""

    return TrialBalanceRow(
        account_id=uuid4(),
        account_code=code,
        account_name=name,
        account_type=account_type,
        opening_debit=D("0.0000"),
        opening_credit=D("0.0000"),
        period_debit=D(period_debit),
        period_credit=D(period_credit),
        closing_debit=D(closing_debit),
        closing_credit=D(closing_credit),
    )


def make_sample_trial_balance() -> TrialBalance:
    """
    Create a balanced sample Trial Balance.

    Sample figures:
        Cash:                 150,000 debit
        Equipment:             50,000 debit
        Supplier payable:      20,000 credit
        Owner's equity:        120,000 credit
        Sales revenue:          90,000 closing credit
        Salary and rent:        30,000 closing debit

    During the period, revenue activity is:
        100,000 credit - 10,000 debit = 90,000

    Total closing debits and credits are both 230,000.
    """

    organization_id = uuid4()
    period_id = uuid4()

    rows = (
        make_row(
            "1000",
            "Cash",
            "asset",
            closing_debit="150000",
        ),
        make_row(
            "1500",
            "Equipment",
            "asset",
            closing_debit="50000",
        ),
        make_row(
            "2000",
            "Supplier Payable",
            "liability",
            closing_credit="20000",
        ),
        make_row(
            "3000",
            "Owner's Equity",
            "equity",
            closing_credit="120000",
        ),
        make_row(
            "4000",
            "Sales Revenue",
            "revenue",
            closing_credit="90000",
            period_debit="10000",
            period_credit="100000",
        ),
        make_row(
            "5000",
            "Operating Expenses",
            "expense",
            closing_debit="30000",
            period_debit="30000",
        ),
    )

    return TrialBalance(
        organization_id=organization_id,
        period_id=period_id,
        period_start=date(2026, 10, 1),
        period_end=date(2026, 10, 31),
        rows=rows,
        total_debits=D("230000.0000"),
        total_credits=D("230000.0000"),
        is_balanced=True,
    )


def test_income_statement_calculates_profit():
    """Revenue minus expenses should equal net income."""

    trial_balance = make_sample_trial_balance()

    statements = build_financial_statements(trial_balance)
    income = statements.income_statement

    assert income.total_revenue == D("90000.0000")
    assert income.total_expenses == D("30000.0000")
    assert income.net_income == D("60000.0000")


def test_balance_sheet_equation_balances():
    """Assets should equal liabilities plus equity."""

    trial_balance = make_sample_trial_balance()

    statements = build_financial_statements(trial_balance)
    position = statements.statement_of_financial_position

    assert position.total_assets == D("200000.0000")
    assert position.total_liabilities == D("20000.0000")
    assert position.total_equity == D("180000.0000")

    assert (
        position.total_assets
        == position.total_liabilities_and_equity
    )
    assert position.difference == D("0.0000")
    assert position.is_balanced is True


def test_unbalanced_trial_balance_is_rejected():
    """The service must reject inconsistent Trial Balance totals."""

    trial_balance = make_sample_trial_balance()

    bad_trial_balance = replace(
        trial_balance,
        total_debits=D("230001.0000"),
    )

    with pytest.raises(FinancialStatementError):
        build_financial_statements(bad_trial_balance)


def test_revenue_and_expense_lines_are_classified_correctly():
    """Income statement lines should use the correct account types."""

    trial_balance = make_sample_trial_balance()

    statements = build_financial_statements(trial_balance)
    income = statements.income_statement

    assert all(
        line.account_type == "revenue"
        for line in income.revenue_lines
    )

    assert all(
        line.account_type == "expense"
        for line in income.expense_lines
    )

    assert len(income.revenue_lines) == 1
    assert len(income.expense_lines) == 1


def test_financial_statements_keep_the_reporting_period():
    """Both statements should identify the selected period."""

    trial_balance = make_sample_trial_balance()

    statements = build_financial_statements(trial_balance)

    assert statements.income_statement.period_start == date(
        2026, 10, 1
    )
    assert statements.income_statement.period_end == date(
        2026, 10, 31
    )

    assert (
        statements.statement_of_financial_position.as_of_date
        == date(2026, 10, 31)
    )
