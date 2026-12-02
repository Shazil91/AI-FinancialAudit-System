
from types import SimpleNamespace
from uuid import uuid4

from app.service.audit_report import (
    _finding_sort_key,
    _risk_assessment,
    generate_audit_report_pdf,
)
from decimal import Decimal

def make_finding(
    severity,
    title="Test finding",
    evidence=None,
):
    return SimpleNamespace(
        finding_id=uuid4(),
        severity=severity,
        title=title,
        check_name="test_check",
        description="Test finding description.",
        recommendation="Investigate this finding.",
        evidence=evidence or {},
    )


def make_statements(
    *,
    balanced=False,
    cash_reconciled=False,
):
    income = SimpleNamespace(
        organization_id=uuid4(),
        period_id=uuid4(),
        period_start="2026-01-01",
        period_end="2026-12-31",
        total_revenue=Decimal("100000"),
        total_expenses=Decimal("60000"),
        net_income=Decimal("40000"),
        revenue_lines=(),
        expense_lines=(),
    )

    position = SimpleNamespace(
        total_assets=Decimal("150000"),
        total_liabilities=Decimal("70000"),
        total_equity=Decimal("80000"),
        total_liabilities_and_equity=Decimal("150000"),
        difference=Decimal("0") if balanced else Decimal("1000"),
        is_balanced=balanced,
        asset_lines=(),
        liability_lines=(),
        equity_lines=(),
    )

    cash_flow = SimpleNamespace(
        operating_cash_flow=Decimal("30000"),
        investing_cash_flow=Decimal("-10000"),
        financing_cash_flow=Decimal("5000"),
        unclassified_cash_flow=Decimal("0"),
        net_change_in_cash=Decimal("25000"),
        opening_cash_balance=Decimal("10000"),
        closing_cash_balance=Decimal("35000"),
        is_reconciled=cash_reconciled,
        unclassified_entries=(),
    )

    return SimpleNamespace(
        income_statement=income,
        statement_of_financial_position=position,
        cash_flow_statement=cash_flow,
    )


def test_risk_assessment_with_multiple_severities():
    findings = (
        make_finding("critical"),
        make_finding("high"),
        make_finding("medium"),
        make_finding("low"),
    )

    result = _risk_assessment(findings)

    assert result == {
    "score": 68,
    "level": "Critical",
}


def test_risk_assessment_caps_score_at_100():
    findings = tuple(
        make_finding("critical")
        for _ in range(5)
    )

    result = _risk_assessment(findings)

    assert result["score"] == 100
    assert result["level"] == "Critical"


def test_risk_assessment_with_no_findings():
    result = _risk_assessment(())

    assert result == {
        "score": 0,
        "level": "No findings",
    }


def test_findings_are_sorted_by_severity():
    findings = [
        make_finding("low", "Low finding"),
        make_finding("high", "High finding"),
        make_finding("critical", "Critical finding"),
        make_finding("medium", "Medium finding"),
    ]

    ordered = sorted(findings, key=_finding_sort_key)

    assert [item.title for item in ordered] == [
        "Critical finding",
        "High finding",
        "Medium finding",
        "Low finding",
    ]


def test_pdf_generation_with_long_evidence():
    long_evidence = {
        "source_references": [
            f"source-row-{index}-" + ("X" * 100)
            for index in range(250)
        ]
    }

    finding = make_finding(
        "high",
        "Long evidence finding",
        long_evidence,
    )

    statements = make_statements(
        balanced=False,
        cash_reconciled=False,
    )

    audit_result = SimpleNamespace(
        findings=(finding,),
        summary={
            "total": 1,
            "high": 1,
            "medium": 0,
            "low": 0,
        },
        entries_reviewed=25,
        posted_entries_reviewed=20,
    )

    pdf_bytes = generate_audit_report_pdf(
        statements=statements,
        audit_result=audit_result,
        ai_explanations=(),
        organization_name="Test Organization",
    )

    assert isinstance(pdf_bytes, bytes)
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 1000


def test_pdf_generation_without_findings():
    statements = make_statements(
        balanced=True,
        cash_reconciled=True,
    )

    audit_result = SimpleNamespace(
        findings=(),
        summary={
            "total": 0,
            "high": 0,
            "medium": 0,
            "low": 0,
        },
        entries_reviewed=0,
        posted_entries_reviewed=0,
    )

    pdf_bytes = generate_audit_report_pdf(
        statements=statements,
        audit_result=audit_result,
        ai_explanations=(),
        organization_name="Test Organization",
    )

    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 1000


def test_risk_assessment_without_high_or_critical_findings():
    findings = tuple(
        [make_finding("medium") for _ in range(13)]
        + [make_finding("low") for _ in range(15)]
    )

    result = _risk_assessment(findings)

    assert result == {
        "score": 100,
        "level": "Elevated",
    }