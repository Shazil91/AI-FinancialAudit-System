
from dataclasses import replace
from datetime import date
from decimal import Decimal
from uuid import uuid4

from app.service.audit_analysis import AuditAnalysisResult
from app.service.financial_statement import (
    FinancialStatements,
    IncomeStatement,
    StatementOfFinancialPosition,
    CashFlowStatement,
)
from app.service.financial_metrics import calculate_financial_metrics


D = Decimal


def make_statements(
    *,
    revenue="90000",
    expenses="30000",
    assets="200000",
    liabilities="20000",
    equity="180000",
    net_income="60000",
    cash_flow=True,
):
    organization_id = uuid4()
    period_id = uuid4()

    income = IncomeStatement(
        organization_id=organization_id,
        period_id=period_id,
        period_start=date(2026, 10, 1),
        period_end=date(2026, 10, 31),
        revenue_lines=(),
        expense_lines=(),
        total_revenue=D(revenue),
        total_expenses=D(expenses),
        net_income=D(net_income),
    )

    position = StatementOfFinancialPosition(
        organization_id=organization_id,
        period_id=period_id,
        as_of_date=date(2026, 10, 31),
        asset_lines=(),
        liability_lines=(),
        equity_lines=(),
        total_assets=D(assets),
        total_liabilities=D(liabilities),
        total_equity=D(equity),
        total_liabilities_and_equity=D(liabilities) + D(equity),
        difference=D(assets) - D(liabilities) - D(equity),
        is_balanced=D(assets) == D(liabilities) + D(equity),
    )

    cash_flow_statement = None

    if cash_flow:
        cash_flow_statement = CashFlowStatement(
            organization_id=organization_id,
            period_id=period_id,
            period_start=date(2026, 10, 1),
            period_end=date(2026, 10, 31),
            operating_cash_flow=D("50000"),
            investing_cash_flow=D("-10000"),
            financing_cash_flow=D("5000"),
            unclassified_cash_flow=D("0"),
            net_change_in_cash=D("45000"),
            opening_cash_balance=D("10000"),
            closing_cash_balance=D("55000"),
            lines=(),
            unclassified_entries=(),
            is_reconciled=True,
        )

    return FinancialStatements(
        income_statement=income,
        statement_of_financial_position=position,
        cash_flow_statement=cash_flow_statement,
    )


def make_audit_result():
    return AuditAnalysisResult(
        organization_id=uuid4(),
        period_id=uuid4(),
        period_start=date(2026, 10, 1),
        period_end=date(2026, 10, 31),
        entries_reviewed=10,
        posted_entries_reviewed=8,
        findings=(),
        summary={},
    )


def test_financial_metrics_calculate_correct_ratios():
    result = calculate_financial_metrics(
        make_statements(),
        make_audit_result(),
    )

    ratios = {item["name"]: item for item in result["ratios"]}

    assert D(ratios["net_profit_margin"]["value"]) == D("0.6667")
    assert D(ratios["liabilities_to_assets"]["value"]) == D("0.1000")
    assert D(ratios["debt_to_equity"]["value"]) == D("0.1111")
    assert D(ratios["operating_cash_flow_margin"]["value"]) == D("0.5556")
    assert D(ratios["operating_cash_flow_to_net_income"]["value"]) == D("0.8333")


def test_zero_denominators_are_not_calculable():
    statements = make_statements(
        revenue="0",
        assets="0",
        liabilities="0",
        equity="0",
        net_income="0",
    )

    result = calculate_financial_metrics(statements, make_audit_result())
    ratios = {item["name"]: item for item in result["ratios"]}

    for name in (
        "net_profit_margin",
        "liabilities_to_assets",
        "debt_to_equity",
        "operating_cash_flow_margin",
        "operating_cash_flow_to_net_income",
    ):
        assert ratios[name]["value"] is None
        assert ratios[name]["status"] == "not_calculable"


def test_negative_net_income_produces_negative_profit_margin():
    statements = make_statements(
        revenue="90000",
        expenses="110000",
        net_income="-20000",
    )

    result = calculate_financial_metrics(statements, make_audit_result())
    ratios = {item["name"]: item for item in result["ratios"]}

    assert D(ratios["net_profit_margin"]["value"]) == D("-0.2222")


def test_metrics_work_without_cash_flow_statement():
    result = calculate_financial_metrics(
        make_statements(cash_flow=False),
        make_audit_result(),
    )

    assert result["cash_flow"] is None

    ratio_names = {item["name"] for item in result["ratios"]}

    assert "net_profit_margin" in ratio_names
    assert "liabilities_to_assets" in ratio_names
    assert "debt_to_equity" in ratio_names
    assert "operating_cash_flow_margin" not in ratio_names
    assert "operating_cash_flow_to_net_income" not in ratio_names
