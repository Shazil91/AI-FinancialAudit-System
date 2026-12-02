from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

from pypdf import PdfReader

from app.service.financial_statement import (
    CashFlowLine,
    CashFlowStatement,
    FinancialStatements,
    IncomeStatement,
    StatementLine,
    StatementOfFinancialPosition,
)
from app.service.audit_report import generate_audit_report_pdf


def create_sample_report_data():
    organization_id = uuid4()
    period_id = uuid4()

    revenue_line = StatementLine(
        account_id=uuid4(),
        account_code="4000",
        account_name="Sales Revenue",
        account_type="revenue",
        amount=Decimal("150000.00"),
    )

    expense_line = StatementLine(
        account_id=uuid4(),
        account_code="5000",
        account_name="Operating Expenses",
        account_type="expense",
        amount=Decimal("90000.00"),
    )

    asset_line = StatementLine(
        account_id=uuid4(),
        account_code="1000",
        account_name="Cash",
        account_type="asset",
        amount=Decimal("80000.00"),
    )

    liability_line = StatementLine(
        account_id=uuid4(),
        account_code="2000",
        account_name="Accounts Payable",
        account_type="liability",
        amount=Decimal("30000.00"),
    )

    equity_line = StatementLine(
        account_id=uuid4(),
        account_code="3000",
        account_name="Owner Equity",
        account_type="equity",
        amount=Decimal("50000.00"),
    )

    income_statement = IncomeStatement(
        organization_id=organization_id,
        period_id=period_id,
        period_start=date(2026, 1, 1),
        period_end=date(2026, 12, 31),
        revenue_lines=(revenue_line,),
        expense_lines=(expense_line,),
        total_revenue=Decimal("150000.00"),
        total_expenses=Decimal("90000.00"),
        net_income=Decimal("60000.00"),
    )

    financial_position = StatementOfFinancialPosition(
        organization_id=organization_id,
        period_id=period_id,
        as_of_date=date(2026, 12, 31),
        asset_lines=(asset_line,),
        liability_lines=(liability_line,),
        equity_lines=(equity_line,),
        total_assets=Decimal("80000.00"),
        total_liabilities=Decimal("30000.00"),
        total_equity=Decimal("50000.00"),
        total_liabilities_and_equity=Decimal("80000.00"),
        difference=Decimal("0.00"),
        is_balanced=True,
    )

    cash_flow_statement = CashFlowStatement(
        organization_id=organization_id,
        period_id=period_id,
        period_start=date(2026, 1, 1),
        period_end=date(2026, 12, 31),
        operating_cash_flow=Decimal("20000.00"),
        investing_cash_flow=Decimal("-5000.00"),
        financing_cash_flow=Decimal("10000.00"),
        unclassified_cash_flow=Decimal("0.00"),
        net_change_in_cash=Decimal("25000.00"),
        opening_cash_balance=Decimal("55000.00"),
        closing_cash_balance=Decimal("80000.00"),
        lines=(
            CashFlowLine(
                account_id=uuid4(),
                account_code="4000",
                account_name="Sales Revenue",
                category="operating",
                amount=Decimal("20000.00"),
            ),
        ),
        unclassified_entries=(),
        is_reconciled=True,
    )

    statements = FinancialStatements(
        income_statement=income_statement,
        statement_of_financial_position=financial_position,
        cash_flow_statement=cash_flow_statement,
    )

    finding = SimpleNamespace(
        finding_id="test-unbalanced-entry",
        check_name="unbalanced_journal_entry",
        severity="high",
        title="Posted journal entry is not balanced",
        description="The debit and credit totals do not match.",
        recommendation="Review the journal entry and supporting records.",
        evidence={
            "reference": "JE-001",
            "total_debits": "1000",
            "total_credits": "900",
        },
    )

    audit_result = SimpleNamespace(
        organization_id=organization_id,
        period_id=period_id,
        period_start=date(2026, 1, 1),
        period_end=date(2026, 12, 31),
        entries_reviewed=10,
        posted_entries_reviewed=8,
        findings=(finding,),
        summary={
            "total": 1,
            "high": 1,
            "medium": 0,
            "low": 0,
        },
    )

    explanation = SimpleNamespace(
        finding_id="test-unbalanced-entry",
        explanation="The journal entry has unequal debit and credit totals.",
        risk_context="This may affect accounting accuracy.",
        recommended_actions=[
            "Inspect the original supporting records.",
            "Correct the entry if an error is confirmed.",
        ],
        limitations="The underlying cause has not been established.",
    )

    return statements, audit_result, (explanation,)


def _extract_pdf_text(pdf_bytes: bytes) -> str:
    reader = PdfReader(__import__("io").BytesIO(pdf_bytes))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def test_generate_real_pdf_report():
    statements, audit_result, explanations = create_sample_report_data()

    pdf_bytes = generate_audit_report_pdf(
        statements=statements,
        audit_result=audit_result,
        ai_explanations=explanations,
        organization_name="Demo Financial Company",
    )

    assert isinstance(pdf_bytes, bytes)
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 1000
    assert b"%%EOF" in pdf_bytes


def test_generate_pdf_without_ai_explanations():
    statements, audit_result, _ = create_sample_report_data()

    pdf_bytes = generate_audit_report_pdf(
        statements=statements,
        audit_result=audit_result,
        ai_explanations=(),
    )

    assert pdf_bytes.startswith(b"%PDF-")
    assert b"%%EOF" in pdf_bytes


def test_generate_pdf_without_cash_flow_statement():
    statements, audit_result, explanations = create_sample_report_data()

    statements_without_cash_flow = FinancialStatements(
        income_statement=statements.income_statement,
        statement_of_financial_position=(
            statements.statement_of_financial_position
        ),
        cash_flow_statement=None,
    )

    pdf_bytes = generate_audit_report_pdf(
        statements=statements_without_cash_flow,
        audit_result=audit_result,
        ai_explanations=explanations,
    )

    assert pdf_bytes.startswith(b"%PDF-")
    assert b"%%EOF" in pdf_bytes


def test_ai_financial_commentary_is_suppressed_without_posted_entries():
    statements, audit_result, explanations = create_sample_report_data()

    # Deliberately retain apparently balanced/reconciled statement values:
    # the report must rely on the absence of posted ledger entries and must
    # not let AI commentary turn empty-ledger checks into positive conclusions.
    audit_result.entries_reviewed = 0
    audit_result.posted_entries_reviewed = 0
    audit_result.findings = ()
    audit_result.summary = {"total": 0, "high": 0, "medium": 0, "low": 0}

    contradictory_analysis = SimpleNamespace(
        executive_summary="The company has a balanced financial position.",
        financial_performance="Revenue and expenses show strong performance.",
        financial_position="The balance sheet is balanced.",
        liquidity_assessment="Liquidity is healthy.",
        cash_flow_analysis="Cash-flow reconciliation passed.",
        audit_risk_assessment="Audit risk is low.",
        overall_assessment="The financial statements are reliable.",
        key_observations=["The company has positive cash balances."],
        recommended_actions=["Continue current operations."],
        data_limitations=["No material limitations identified."],
    )

    pdf_bytes = generate_audit_report_pdf(
        statements=statements,
        audit_result=audit_result,
        ai_explanations=explanations,
        financial_analysis=contradictory_analysis,
    )
    report_text = _extract_pdf_text(pdf_bytes)

    assert "AI financial commentary is suppressed" in report_text
    assert "no posted accounting entries were available" in report_text
    assert "This does not mean that the company had no financial activity" in report_text

    assert "The balance sheet is balanced" not in report_text
    assert "Cash-flow reconciliation passed" not in report_text
    assert "Audit risk is low" not in report_text
    assert "The financial statements are reliable" not in report_text
    assert "The company has positive cash balances" not in report_text
