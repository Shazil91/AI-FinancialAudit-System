import json
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from html import escape
from io import BytesIO
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.service.audit_analysis import AuditAnalysisResult
from app.service.financial_statement import FinancialStatements


# ---------------------------------------------------------------------------
# Formatting and normalization helpers
# ---------------------------------------------------------------------------

def _decimal(value: Any) -> Decimal | None:
    """Convert a value to Decimal without silently accepting invalid numbers."""
    if value is None or value == "":
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return result if result.is_finite() else None


def _money(value: Any) -> str:
    """Format a numeric amount; show unavailable values explicitly."""
    number = _decimal(value)
    return "Not available" if number is None else f"{number:,.2f}"


def _display_money(value: Any, *, assessable: bool) -> str:
    """Avoid presenting empty-ledger zeroes as actual financial balances."""
    return _money(value) if assessable else "Not assessable"


def _period_end_date(value: Any):
    """Normalize a date/datetime/ISO date for report-period status."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if hasattr(value, "year") and hasattr(value, "month") and hasattr(value, "day"):
        return value
    try:
        return datetime.fromisoformat(str(value)).date()
    except (TypeError, ValueError):
        return None


def _safe_text(value: Any) -> str:
    """Escape untrusted text before inserting it into ReportLab Paragraphs."""
    return escape(str(value if value is not None else ""))


def _paragraph(value: Any, style: ParagraphStyle) -> Paragraph:
    return Paragraph(_safe_text(value), style)


def _plain_value(value: Any) -> str:
    """Convert enums and ordinary values into readable text."""
    value = getattr(value, "value", value)
    return str(value if value is not None else "")


def _severity_value(finding: Any) -> str:
    return _plain_value(getattr(finding, "severity", "")).strip().lower()


def _finding_sort_key(finding: Any) -> tuple:
    priority = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    return (
        priority.get(_severity_value(finding), 4),
        str(getattr(finding, "title", "")).lower(),
    )


def _risk_assessment(findings: tuple) -> dict:
    """
    Return a screening-priority score and severity-aware level.

    This is a configured prioritization score, not a probability,
    fraud indicator, materiality calculation, or formal audit risk.
    """
    weights = {"critical": 30, "high": 25, "medium": 10, "low": 3}
    severities = [_severity_value(item) for item in findings]
    score = min(
        sum(weights.get(severity, 0) for severity in severities),
        100,
    )

    if "critical" in severities:
        level = "Critical"
    elif "high" in severities:
        level = "High"
    elif score == 0:
        level = "No findings"
    elif score >= 50:
        level = "Elevated"
    elif score >= 20:
        level = "Moderate"
    else:
        level = "Low"

    return {"score": score, "level": level}


def _make_table(
    rows: list[list[Any]],
    *,
    widths: list[float] | None = None,
    header: bool = True,
    repeat_rows: int | None = None,
) -> Table:
    """Create a consistently styled, row-splittable ReportLab table."""
    table = Table(
        rows,
        colWidths=widths,
        repeatRows=(1 if header else 0) if repeat_rows is None else repeat_rows,
        hAlign="LEFT",
        splitByRow=1,
    )
    commands = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#D8DEE8")),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    if header:
        commands.extend([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#243B53")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ])
        if len(rows) > 1:
            commands.append((
                "ROWBACKGROUNDS",
                (0, 1),
                (-1, -1),
                [colors.white, colors.HexColor("#F4F7FA")],
            ))
    table.setStyle(TableStyle(commands))
    return table


def _section_heading(title: str, styles: dict) -> list[Any]:
    return [
        Spacer(1, 7),
        Paragraph(_safe_text(title), styles["Section"]),
        HRFlowable(
            width="100%",
            thickness=0.8,
            color=colors.HexColor("#CBD5E1"),
            spaceAfter=7,
        ),
    ]


def _statement_line_rows(lines: Any, styles: dict) -> list[list[Any]]:
    rows = [[
        Paragraph("Account code", styles["TableHeader"]),
        Paragraph("Account name", styles["TableHeader"]),
        Paragraph("Amount", styles["TableHeader"]),
    ]]
    for line in lines or ():
        rows.append([
            _paragraph(getattr(line, "account_code", ""), styles["TableCell"]),
            _paragraph(getattr(line, "account_name", ""), styles["TableCell"]),
            _paragraph(
                _money(getattr(line, "amount", None)),
                styles["TableCellRight"],
            ),
        ])
    if len(rows) == 1:
        rows.append([
            Paragraph("No account lines available.", styles["TableCell"]),
            "",
            "",
        ])
    return rows


def _evidence_paragraph(evidence: Any, style: ParagraphStyle) -> Paragraph:
    """Render structured evidence safely, with line breaks for long tokens."""
    raw = json.dumps(
        evidence,
        indent=2,
        sort_keys=True,
        default=str,
        ensure_ascii=True,
    )
    escaped = _safe_text(raw)
    escaped = re.sub(
        r"\S{45}",
        lambda match: match.group(0) + "&#8203;",
        escaped,
    )
    return Paragraph(escaped.replace("\n", "<br/>"), style)


def _metric_field(metric: Any, name: str, default: Any = None) -> Any:
    if isinstance(metric, dict):
        return metric.get(name, default)
    return getattr(metric, name, default)


def _format_ratio(name: str, value: Any) -> str:
    """
    Format known ratio metrics as percentages.

    The underlying metric remains unchanged. Unknown metrics are shown
    as supplied because their units cannot safely be inferred here.
    """
    if value is None:
        return "Not calculable"

    number = _decimal(value)
    if number is None:
        return "Not available"

    percentage_metrics = {
        "net_profit_margin",
        "liabilities_to_assets",
        "debt_to_equity",
        "operating_cash_flow_margin",
        "operating_cash_flow_to_net_income",
    }
    if name in percentage_metrics:
        return f"{number * Decimal('100'):.2f}%"
    return str(value)


_RATIO_LABELS = {
    "net_profit_margin": "Net Profit Margin",
    "liabilities_to_assets": "Liabilities to Assets",
    # The existing metric is total liabilities / equity, not necessarily
    # interest-bearing debt / equity. Use a label that reflects that.
    "debt_to_equity": "Liabilities to Equity",
    "operating_cash_flow_margin": "Operating Cash Flow Margin",
    "operating_cash_flow_to_net_income": (
        "Operating Cash Flow to Net Income"
    ),
}


def _reconciliation_counts(data: dict) -> tuple[int, int, int]:
    """Read examined counts defensively; malformed values become zero."""
    def count(key: str) -> int:
        try:
            return max(0, int(data.get(key, 0) or 0))
        except (TypeError, ValueError):
            return 0

    return (
        count("records_examined"),
        count("bank_transactions_examined"),
        count("comparison_transactions_examined"),
    )


def _reconciliation_status(data: dict) -> tuple[str, str]:
    """
    Derive only a conservative display status from examined counts.

    Counts of zero must never be presented as a successful reconciliation.
    A non-zero count alone also does not prove that reconciliation passed.
    """
    _, bank_count, comparison_count = _reconciliation_counts(data)
    if bank_count == 0 and comparison_count == 0:
        return "Not performed — no eligible records", "warning"
    if bank_count == 0 or comparison_count == 0:
        return "Incomplete — one transaction set is empty", "warning"
    return "Performed — review matching results and exceptions", "normal"


def _draw_page(canvas, document):
    """Draw a consistent header and footer on every page."""
    canvas.saveState()
    page_width, page_height = A4

    canvas.setFont("Helvetica-Bold", 8)
    canvas.setFillColor(colors.HexColor("#486581"))
    canvas.drawString(
        18 * mm,
        page_height - 12 * mm,
        "AI-ASSISTED FINANCIAL AUDIT REPORT",
    )
    canvas.setStrokeColor(colors.HexColor("#D8DEE8"))
    canvas.line(
        18 * mm,
        page_height - 15 * mm,
        page_width - 18 * mm,
        page_height - 15 * mm,
    )

    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(colors.HexColor("#627D98"))
    canvas.drawString(
        18 * mm,
        10 * mm,
        "Confidential — For review by qualified finance professionals",
    )
    canvas.drawRightString(
        page_width - 18 * mm,
        10 * mm,
        f"Page {document.page}",
    )
    canvas.restoreState()


# ---------------------------------------------------------------------------
# PDF report
# ---------------------------------------------------------------------------

def generate_audit_report_pdf(
    *,
    statements: FinancialStatements,
    audit_result: AuditAnalysisResult,
    ai_explanations: tuple = (),
    organization_name: str | None = None,
    financial_metrics: dict | None = None,
    reconciliation: dict | None = None,
    financial_analysis=None,
) -> bytes:
    """
    Generate an AI-assisted financial audit report as PDF bytes.

    Existing public function signature is preserved. Financial values and
    accounting calculations are supplied by the existing services; this
    module formats and presents them only.
    """
    output = BytesIO()
    document = SimpleDocTemplate(
        output,
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=22 * mm,
        bottomMargin=18 * mm,
        title="AI-Assisted Financial Audit Report",
        author="AI Financial Audit System",
        allowSplitting=1,
    )

    base = getSampleStyleSheet()
    styles = {
        "Title": ParagraphStyle(
            "ReportTitle", parent=base["Title"],
            fontName="Helvetica-Bold", fontSize=20, leading=25,
            alignment=TA_CENTER, textColor=colors.HexColor("#102A43"),
            spaceAfter=8,
        ),
        "Subtitle": ParagraphStyle(
            "ReportSubtitle", parent=base["Normal"],
            fontSize=10, leading=15, alignment=TA_CENTER,
            textColor=colors.HexColor("#627D98"), spaceAfter=12,
        ),
        "Section": ParagraphStyle(
            "ReportSection", parent=base["Heading2"],
            fontName="Helvetica-Bold", fontSize=13, leading=17,
            textColor=colors.HexColor("#102A43"),
            spaceBefore=8, spaceAfter=5,
        ),
        "Subsection": ParagraphStyle(
            "ReportSubsection", parent=base["Heading3"],
            fontName="Helvetica-Bold", fontSize=10, leading=13,
            textColor=colors.HexColor("#334E68"),
            spaceBefore=7, spaceAfter=4,
        ),
        "Body": ParagraphStyle(
            "ReportBody", parent=base["BodyText"],
            fontSize=8.7, leading=12.5,
            textColor=colors.HexColor("#243B53"),
            alignment=TA_LEFT, spaceAfter=5,
        ),
        "Small": ParagraphStyle(
            "ReportSmall", parent=base["BodyText"],
            fontSize=7.7, leading=10.5,
            textColor=colors.HexColor("#486581"),
            wordWrap="CJK",
        ),
        "Warning": ParagraphStyle(
            "ReportWarning", parent=base["BodyText"],
            fontSize=8.7, leading=12.5,
            textColor=colors.HexColor("#9B2C2C"), spaceAfter=5,
        ),
        "TableHeader": ParagraphStyle(
            "ReportTableHeader", parent=base["Normal"],
            fontName="Helvetica-Bold", fontSize=7.5, leading=9.5,
            textColor=colors.white,
        ),
        "TableCell": ParagraphStyle(
            "ReportTableCell", parent=base["Normal"],
            fontSize=7.5, leading=10,
            textColor=colors.HexColor("#243B53"),
            wordWrap="CJK",
        ),
        "TableCellRight": ParagraphStyle(
            "ReportTableCellRight", parent=base["Normal"],
            fontSize=7.5, leading=10, alignment=TA_RIGHT,
            textColor=colors.HexColor("#243B53"),
        ),
        "FindingTitle": ParagraphStyle(
            "ReportFindingTitle", parent=base["Normal"],
            fontName="Helvetica-Bold", fontSize=8.8, leading=11.5,
            textColor=colors.HexColor("#102A43"), spaceAfter=3,
        ),
    }

    income = statements.income_statement
    position = statements.statement_of_financial_position
    cash_flow = statements.cash_flow_statement

    findings = tuple(sorted(
        tuple(audit_result.findings or ()),
        key=_finding_sort_key,
    ))
    explanations_by_id = {
        str(getattr(item, "finding_id", "")): item
        for item in (ai_explanations or ())
    }

    risk = _risk_assessment(findings)
    try:
        posted_entries = max(
            0,
            int(getattr(audit_result, "posted_entries_reviewed", 0) or 0),
        )
    except (TypeError, ValueError):
        posted_entries = 0
    has_posted_entries = posted_entries > 0

    high_count = sum(
        _severity_value(item) in {"critical", "high"} for item in findings
    )
    medium_count = sum(
        _severity_value(item) == "medium" for item in findings
    )
    low_count = sum(
        _severity_value(item) == "low" for item in findings
    )

    story: list[Any] = []

    # Cover and report information
    story.extend([
        Spacer(1, 18 * mm),
        Paragraph("Financial Audit Analysis Report", styles["Title"]),
        Paragraph(
            "Financial statements and automated audit-screening results",
            styles["Subtitle"],
        ),
        Spacer(1, 8 * mm),
    ])

    generated_at = datetime.now(timezone.utc)
    period_end = _period_end_date(income.period_end)
    is_interim_report = (
        period_end is not None and generated_at.date() < period_end
    )
    report_status = (
        "Interim — accounting period has not ended"
        if is_interim_report
        else "Period end reached"
    )

    report_information = [
        ("Organization", organization_name or str(income.organization_id)),
        ("Organization ID", str(income.organization_id)),
        ("Accounting period ID", str(income.period_id)),
        ("Reporting period", f"{income.period_start} to {income.period_end}"),
        ("Report status", report_status),
        (
            "Report generated (UTC)",
            generated_at.strftime("%Y-%m-%d %H:%M:%S"),
        ),
    ]
    info_rows = [[
        Paragraph("Report detail", styles["TableHeader"]),
        Paragraph("Value", styles["TableHeader"]),
    ]]
    info_rows.extend([
        [_paragraph(label, styles["TableCell"]),
         _paragraph(value, styles["TableCell"])]
        for label, value in report_information
    ])
    story.append(_make_table(info_rows, widths=[48 * mm, 112 * mm]))

    story.extend(_section_heading("Important Notice", styles))
    story.append(Paragraph(
        "This document is an AI-assisted financial analysis and automated "
        "screening report. It is not an independent auditor's report, audit "
        "opinion, assurance engagement, or certification. Findings require "
        "verification by a qualified professional using appropriate "
        "supporting evidence.",
        styles["Body"],
    ))
    if is_interim_report:
        story.append(Paragraph(
            "INTERIM REPORT: This report was generated before the accounting "
            "period end date. The period is still in progress; figures and "
            "screening results may change as additional transactions are "
            "recorded, reviewed, and posted. Do not treat this report as a "
            "final year-end report.",
            styles["Warning"],
        ))
    if not has_posted_entries:
        story.append(Paragraph(
            "IMPORTANT: No posted accounting journal entries were available "
            "for this period. Financial statement balances, ratios, balance "
            "sheet status, cash flow reconciliation, and automated audit "
            "risk cannot be meaningfully assessed from an empty posted "
            "ledger. Zero balances or zero findings must not be interpreted "
            "as evidence that the company had no activity, has no financial "
            "risks, or has complete and accurate records.",
            styles["Warning"],
        ))

    # 1. Executive summary
    story.extend(_section_heading("1. Executive Summary", styles))
    summary_rows = [[
        Paragraph("Measure", styles["TableHeader"]),
        Paragraph("Value", styles["TableHeader"]),
    ]]
    for label, value in [
        ("Total revenue", income.total_revenue),
        ("Total expenses", income.total_expenses),
        ("Net income", income.net_income),
        ("Total assets", position.total_assets),
        ("Total liabilities", position.total_liabilities),
        ("Total equity", position.total_equity),
    ]:
        summary_rows.append([
            _paragraph(label, styles["TableCell"]),
            _paragraph(_display_money(value, assessable=has_posted_entries), styles["TableCellRight"]),
        ])
    story.append(_make_table(summary_rows, widths=[80 * mm, 80 * mm]))
    if not has_posted_entries:
        story.append(Paragraph(
            "Financial amounts are shown as not assessable because no posted "
            "journal entries were available. The underlying zero values are "
            "system calculations from an empty ledger, not verified company "
            "balances.",
            styles["Small"],
        ))
    story.append(Spacer(1, 6))

    risk_rows = [
        [Paragraph("Screening risk measure", styles["TableHeader"]),
         Paragraph("Result", styles["TableHeader"])],
        [_paragraph("Overall screening score", styles["TableCell"]),
         _paragraph(
             f"{risk['score']} / 100" if has_posted_entries else "Not assessed",
             styles["TableCell"],
         )],
        [_paragraph("Overall screening level", styles["TableCell"]),
         _paragraph(
             risk["level"] if has_posted_entries
             else "Insufficient accounting data",
             styles["TableCell"],
         )],
    ]
    story.append(_make_table(risk_rows, widths=[80 * mm, 80 * mm]))
    story.append(Paragraph(
        (
            "No screening score is calculated because no posted accounting "
            "entries were available for review."
            if not has_posted_entries
            else
            "Scoring method: critical = 30 points, high = 25 points, "
            "medium = 10 points, and low = 3 points per finding. The score "
            "is capped at 100. It is a prioritization aid based on "
            "configured findings, not a probability of fraud, a materiality "
            "calculation, or a formal audit risk assessment."
        ),
        styles["Small"],
    ))
    story.append(Spacer(1, 6))

    audit_summary_rows = [
        [Paragraph("Audit screening measure", styles["TableHeader"]),
         Paragraph("Count", styles["TableHeader"])],
        [_paragraph("Total findings", styles["TableCell"]),
         _paragraph(len(findings), styles["TableCell"])],
        [_paragraph("High / critical severity", styles["TableCell"]),
         _paragraph(high_count, styles["TableCell"])],
        [_paragraph("Medium severity", styles["TableCell"]),
         _paragraph(medium_count, styles["TableCell"])],
        [_paragraph("Low severity", styles["TableCell"]),
         _paragraph(low_count, styles["TableCell"])],
    ]
    story.append(_make_table(
        audit_summary_rows, widths=[80 * mm, 80 * mm]
    ))
    story.append(Paragraph(
        f"Accounting entries reviewed: "
        f"{getattr(audit_result, 'entries_reviewed', 'Not available')}. "
        f"Posted entries reviewed: "
        f"{getattr(audit_result, 'posted_entries_reviewed', 'Not available')}.",
        styles["Body"],
    ))

    # Financial statement warnings
    story.extend(_section_heading(
        "Important Financial Statement Warnings", styles
    ))
    if not has_posted_entries:
        story.append(Paragraph(
            "NOT ASSESSABLE: No posted accounting entries were available. "
            "A zero-amount balance sheet may appear mathematically balanced, "
            "but this does not demonstrate that the company's financial "
            "position is complete, accurate, or actually zero.",
            styles["Warning"],
        ))
    elif not position.is_balanced:
        story.append(Paragraph(
            "WARNING: The statement of financial position is unbalanced. "
            "Total assets do not equal total liabilities and equity. "
            "Investigate the difference before relying on the reported "
            "financial position.",
            styles["Warning"],
        ))
    else:
        story.append(Paragraph(
            "The statement of financial position balances based on the "
            "accounting records provided. This mathematical agreement does "
            "not independently establish the completeness or accuracy of "
            "those records.",
            styles["Body"],
        ))

    if cash_flow is None:
        story.append(Paragraph(
            "WARNING: No cash flow statement was generated. Cash flow "
            "information is unavailable in this report.",
            styles["Warning"],
        ))
    elif not cash_flow.is_reconciled:
        story.append(Paragraph(
            "WARNING: The cash flow statement did not reconcile. Investigate "
            "the difference between opening cash, cash movements, and "
            "closing cash.",
            styles["Warning"],
        ))

    if cash_flow is not None and cash_flow.unclassified_entries:
        story.append(Paragraph(
            f"WARNING: {len(cash_flow.unclassified_entries)} cash flow "
            "item(s) remain unclassified. Review the account mappings and "
            "supporting transactions.",
            styles["Warning"],
        ))

    # 2. Income statement
    story.extend(_section_heading("2. Income Statement", styles))
    story.append(Paragraph("Revenue", styles["Subsection"]))
    story.append(_make_table(
        _statement_line_rows(income.revenue_lines, styles),
        widths=[28 * mm, 92 * mm, 40 * mm],
    ))
    story.append(Spacer(1, 5))
    story.append(Paragraph("Expenses", styles["Subsection"]))
    story.append(_make_table(
        _statement_line_rows(income.expense_lines, styles),
        widths=[28 * mm, 92 * mm, 40 * mm],
    ))
    story.append(Spacer(1, 5))
    income_totals = [
        [_paragraph("Total revenue", styles["TableCell"]),
         _paragraph(_display_money(income.total_revenue, assessable=has_posted_entries), styles["TableCellRight"])],
        [_paragraph("Total expenses", styles["TableCell"]),
         _paragraph(_display_money(income.total_expenses, assessable=has_posted_entries), styles["TableCellRight"])],
        [_paragraph("Net income", styles["TableCell"]),
         _paragraph(_display_money(income.net_income, assessable=has_posted_entries), styles["TableCellRight"])],
    ]
    story.append(_make_table(
        income_totals, widths=[120 * mm, 40 * mm], header=False
    ))

    # 3. Statement of financial position
    story.extend(_section_heading(
        "3. Statement of Financial Position", styles
    ))
    for label, lines in [
        ("Assets", position.asset_lines),
        ("Liabilities", position.liability_lines),
        ("Equity", position.equity_lines),
    ]:
        story.append(Paragraph(label, styles["Subsection"]))
        story.append(_make_table(
            _statement_line_rows(lines, styles),
            widths=[28 * mm, 92 * mm, 40 * mm],
        ))
        story.append(Spacer(1, 5))

    position_rows = [
        [_paragraph("Total assets", styles["TableCell"]),
         _paragraph(_display_money(position.total_assets, assessable=has_posted_entries), styles["TableCellRight"])],
        [_paragraph("Total liabilities and equity", styles["TableCell"]),
         _paragraph(_display_money(position.total_liabilities_and_equity, assessable=has_posted_entries),
                    styles["TableCellRight"])],
        [_paragraph("Difference", styles["TableCell"]),
         _paragraph(_display_money(position.difference, assessable=has_posted_entries), styles["TableCellRight"])],
        [_paragraph("Balance sheet balanced", styles["TableCell"]),
         _paragraph(
             "Not assessable — no posted entries"
             if not has_posted_entries
             else ("Yes" if position.is_balanced else "No"),
             styles["TableCellRight"],
         )],
    ]
    story.append(_make_table(
        position_rows, widths=[120 * mm, 40 * mm], header=False
    ))

    # 4. Cash flow statement
    story.extend(_section_heading("4. Cash Flow Statement", styles))
    if cash_flow is None:
        story.append(Paragraph(
            "A cash flow statement was not generated for this report.",
            styles["Body"],
        ))
    else:
        cash_rows = [[
            Paragraph("Cash flow category", styles["TableHeader"]),
            Paragraph("Amount", styles["TableHeader"]),
        ]]
        for label, value in [
            ("Operating activities", cash_flow.operating_cash_flow),
            ("Investing activities", cash_flow.investing_cash_flow),
            ("Financing activities", cash_flow.financing_cash_flow),
            ("Unclassified cash flow", cash_flow.unclassified_cash_flow),
            ("Net change in cash", cash_flow.net_change_in_cash),
            ("Opening cash balance", cash_flow.opening_cash_balance),
            ("Closing cash balance", cash_flow.closing_cash_balance),
        ]:
            cash_rows.append([
                _paragraph(label, styles["TableCell"]),
                _paragraph(_display_money(value, assessable=has_posted_entries), styles["TableCellRight"]),
            ])
        story.append(_make_table(
            cash_rows, widths=[120 * mm, 40 * mm]
        ))
        story.append(Spacer(1, 5))
        story.append(Paragraph(
            "Cash flow reconciliation: "
            + (
                "Not assessable — no posted entries"
                if not has_posted_entries
                else (
                    "Passed" if cash_flow.is_reconciled
                    else "Not reconciled"
                )
            ),
            styles["Body"],
        ))
        if cash_flow.unclassified_entries:
            story.append(Paragraph(
                "Entries with unclassified cash flow activity:",
                styles["Subsection"],
            ))
            for reference in cash_flow.unclassified_entries:
                story.append(Paragraph(
                    "- " + _safe_text(reference), styles["Small"]
                ))
        story.append(Paragraph(
            "Method limitation: cash flow categories are based on account "
            "mappings in the accounting records. This presentation has not "
            "been established as a complete IAS 7 direct-method or "
            "indirect-method statement.",
            styles["Small"],
        ))

    # 5. Audit screening findings
    story.extend(_section_heading("5. Audit Screening Findings", styles))
    if not findings:
        story.append(Paragraph(
            (
                "No findings were generated because no posted accounting "
                "entries were available for review. This is not evidence "
                "that the company has no financial risks or that its "
                "records are free from misstatement or fraud."
                if not has_posted_entries
                else
                "No findings were generated by the configured automated "
                "screening checks. This does not establish that the "
                "financial records are free from material misstatement "
                "or fraud."
            ),
            styles["Body"],
        ))

    for index, finding in enumerate(findings, start=1):
        story.append(Paragraph(
            f"{index}. {_safe_text(getattr(finding, 'title', 'Untitled finding'))}",
            styles["FindingTitle"],
        ))
        story.append(Paragraph(
            f"Severity: {_safe_text(_severity_value(finding)).upper()}",
            styles["Small"],
        ))
        story.append(Paragraph(
            f"Check: {_safe_text(getattr(finding, 'check_name', ''))}",
            styles["Small"],
        ))
        description = getattr(finding, "description", "")
        recommendation = getattr(finding, "recommendation", "")
        story.append(Paragraph(
            f"Description: {_safe_text(description)}", styles["Body"]
        ))
        story.append(Paragraph(
            f"Deterministic recommendation: {_safe_text(recommendation)}",
            styles["Body"],
        ))
        evidence = getattr(finding, "evidence", None)
        if evidence:
            story.append(Paragraph(
                "Evidence references:", styles["Subsection"]
            ))
            story.append(_evidence_paragraph(evidence, styles["Small"]))
        story.append(Spacer(1, 7))

    # 6. AI-assisted finding explanations
    story.extend(_section_heading(
        "6. AI-Assisted Finding Explanations", styles
    ))
    if not findings:
        story.append(Paragraph(
            "No audit findings were generated that require AI explanations.",
            styles["Body"],
        ))
    elif not ai_explanations:
        story.append(Paragraph(
            "AI explanations are unavailable for the findings in this report.",
            styles["Body"],
        ))
    else:
        missing_explanations = 0
        for finding in findings:
            finding_id = str(getattr(finding, "finding_id", ""))
            explanation = explanations_by_id.get(finding_id)
            if explanation is None:
                missing_explanations += 1
                continue

            story.append(Paragraph(
                f"Finding: {_safe_text(getattr(finding, 'title', ''))}",
                styles["FindingTitle"],
            ))
            story.append(Paragraph(
                f"Finding ID: {_safe_text(finding_id)}", styles["Small"]
            ))
            story.append(Paragraph(
                f"Explanation: {_safe_text(getattr(explanation, 'explanation', ''))}",
                styles["Body"],
            ))
            story.append(Paragraph(
                f"Risk context: {_safe_text(getattr(explanation, 'risk_context', ''))}",
                styles["Body"],
            ))
            actions = getattr(explanation, "recommended_actions", ()) or ()
            if actions:
                story.append(Paragraph(
                    "Recommended actions:", styles["Subsection"]
                ))
                for action in actions:
                    story.append(Paragraph(
                        "- " + _safe_text(action), styles["Body"]
                    ))
            limitations_text = getattr(explanation, "limitations", "")
            if limitations_text:
                story.append(Paragraph(
                    f"Limitations: {_safe_text(limitations_text)}",
                    styles["Small"],
                ))
            story.append(Spacer(1, 7))

        if missing_explanations:
            story.append(Paragraph(
                f"AI explanations were not available for "
                f"{missing_explanations} finding(s).",
                styles["Warning"],
            ))

    # 7. Financial metrics, reconciliation and AI analysis
    if any(item is not None for item in (
        financial_metrics, reconciliation, financial_analysis
    )):
        story.extend(_section_heading(
            "7. Financial Metrics and AI Analysis", styles
        ))

    if financial_metrics is not None:
        story.append(Paragraph(
            "Financial Ratios", styles["Subsection"]
        ))
        ratio_rows = [[
            Paragraph("Metric", styles["TableHeader"]),
            Paragraph("Value", styles["TableHeader"]),
            Paragraph("Status", styles["TableHeader"]),
            Paragraph("Explanation", styles["TableHeader"]),
        ]]
        ratios = financial_metrics.get("ratios", []) or []
        for metric in ratios:
            name = str(_metric_field(metric, "name", "") or "")
            value = _metric_field(metric, "value")
            status = _metric_field(metric, "status", "")
            explanation = _metric_field(metric, "explanation", "")
            if not has_posted_entries:
                status = "Not assessed"
                explanation = (
                    "No posted accounting entries were available; this "
                    "ratio cannot be meaningfully assessed."
                )
            display_name = _RATIO_LABELS.get(
                name, name.replace("_", " ").title() or "Unnamed metric"
            )
            displayed_ratio = (
                "Not assessable — no posted entries"
                if not has_posted_entries
                else _format_ratio(name, value)
            )
            ratio_rows.append([
                _paragraph(display_name, styles["TableCell"]),
                _paragraph(displayed_ratio, styles["TableCell"]),
                _paragraph(_plain_value(status), styles["TableCell"]),
                _paragraph(explanation, styles["TableCell"]),
            ])
        if len(ratio_rows) > 1:
            story.append(_make_table(
                ratio_rows,
                widths=[38 * mm, 24 * mm, 28 * mm, 70 * mm],
            ))
        else:
            story.append(Paragraph(
                "No financial ratios were available.", styles["Body"]
            ))
        story.append(Paragraph(
            "Percentage presentation is for display only. Underlying "
            "financial metric values are not modified by this report.",
            styles["Small"],
        ))

    if reconciliation is not None:
        story.append(Paragraph(
            "Transaction Reconciliation", styles["Subsection"]
        ))
        story.append(Paragraph(
            "Document-level reconciliation of extracted candidate "
            "transactions. A suggested match is not an approval, does not "
            "post an accounting entry, and is not included in the financial "
            "statements unless separately reviewed and posted through the "
            "accounting workflow.",
            styles["Warning"],
        ))
        records_count, bank_count, comparison_count = (
            _reconciliation_counts(reconciliation)
        )
        status_text, status_kind = _reconciliation_status(reconciliation)
        story.append(Paragraph(
            f"<b>Overall status:</b> {_safe_text(status_text)}",
            styles["Warning"] if status_kind == "warning" else styles["Body"],
        ))

        reconciliation_rows = [[
            Paragraph("Reconciliation measure", styles["TableHeader"]),
            Paragraph("Count / value", styles["TableHeader"]),
        ]]
        summary_data = reconciliation.get("summary", {}) or {}
        if isinstance(summary_data, dict):
            for name, value in summary_data.items():
                reconciliation_rows.append([
                    _paragraph(str(name).replace("_", " ").title(),
                               styles["TableCell"]),
                    _paragraph(_plain_value(value), styles["TableCell"]),
                ])
        if len(reconciliation_rows) > 1:
            story.append(_make_table(
                reconciliation_rows, widths=[110 * mm, 50 * mm]
            ))
        else:
            story.append(Paragraph(
                "No reconciliation summary was available.", styles["Body"]
            ))

        count_rows = [
            [_paragraph("Records examined", styles["TableCell"]),
             _paragraph(records_count, styles["TableCellRight"])],
            [_paragraph("Bank transactions examined", styles["TableCell"]),
             _paragraph(bank_count, styles["TableCellRight"])],
            [_paragraph("Comparison transactions examined", styles["TableCell"]),
             _paragraph(comparison_count, styles["TableCellRight"])],
        ]
        story.append(_make_table(
            count_rows, widths=[110 * mm, 50 * mm], header=False
        ))

        limitations_list = reconciliation.get("limitations", []) or []
        for limitation in limitations_list:
            story.append(Paragraph(
                "- " + _safe_text(limitation), styles["Small"]
            ))

        if bank_count == 0 and comparison_count == 0:
            story.append(Paragraph(
                "No matching conclusion can be drawn because no eligible "
                "bank or comparison transactions were examined.",
                styles["Warning"],
            ))
        elif bank_count == 0 or comparison_count == 0:
            story.append(Paragraph(
                "Reconciliation is incomplete because one side of the "
                "comparison contains no examined transactions.",
                styles["Warning"],
            ))
        else:
            story.append(Paragraph(
                "The presence of examined transactions does not itself "
                "mean that all transactions matched. Review the summary, "
                "exceptions, unmatched items, and limitations before "
                "treating reconciliation as complete.",
                styles["Small"],
            ))

    if financial_analysis is not None:
        if not has_posted_entries:
            # Do not render model-generated financial conclusions when the
            # ledger contains no posted entries. A warning alone is not
            # sufficient because generated text may still contradict the
            # deterministic accounting status shown elsewhere in the PDF.
            story.append(Paragraph(
                "AI financial commentary is suppressed because no posted "
                "accounting entries were available for this period. The "
                "system therefore cannot present supported conclusions about "
                "financial performance, financial position, liquidity, cash "
                "flow, or audit risk. This does not mean that the company had "
                "no financial activity. Review the source documents and "
                "complete, approve, and post the accounting records before "
                "generating a financial assessment.",
                styles["Warning"],
            ))
        else:
            analysis_sections = [
                ("Executive Summary", "executive_summary"),
                ("Financial Performance", "financial_performance"),
                ("Financial Position", "financial_position"),
                ("Liquidity Assessment", "liquidity_assessment"),
                ("Cash Flow Analysis", "cash_flow_analysis"),
                ("Audit Risk Assessment", "audit_risk_assessment"),
                ("Overall Assessment", "overall_assessment"),
            ]
            for heading, attribute in analysis_sections:
                content = getattr(financial_analysis, attribute, None)
                if content:
                    story.append(Paragraph(
                        _safe_text(heading), styles["Subsection"]
                    ))
                    story.append(Paragraph(
                        _safe_text(content), styles["Body"]
                    ))

            for heading, attribute in [
                ("Key Observations", "key_observations"),
                ("Recommended Actions", "recommended_actions"),
                ("Data Limitations Identified by AI", "data_limitations"),
            ]:
                items = getattr(financial_analysis, attribute, None) or ()
                story.append(Paragraph(
                    _safe_text(heading), styles["Subsection"]
                ))
                if items:
                    for item in items:
                        story.append(Paragraph(
                            "- " + _safe_text(item), styles["Body"]
                        ))
                else:
                    story.append(Paragraph(
                        "None supplied.", styles["Body"]
                    ))
    elif financial_metrics is not None:
        story.append(Paragraph(
            "AI financial interpretation was unavailable. The deterministic "
            "financial statements and ratios remain available for "
            "professional review.",
            styles["Warning"],
        ))

    # 8. Scope and limitations
    story.extend(_section_heading("8. Scope and Limitations", styles))
    limitations = [
        *(
            ["This is an interim report generated before the accounting "
             "period end date; additional activity may change the results."]
            if is_interim_report else []
        ),
        "Automated screening checks only the conditions implemented in "
        "the system. They do not cover every possible audit risk.",
        "Unusual transaction indicators are heuristic signals and do not "
        "establish fraud, misconduct, or intentional wrongdoing.",
        "AI-generated explanations are contextual assistance. They must "
        "be checked against original records and other evidence.",
        "The accuracy of the report depends on the completeness, accuracy, "
        "classification, and authorization of the source data.",
        "A balanced trial balance or balance sheet does not, by itself, "
        "establish that all transactions, assets, liabilities, income, or "
        "expenses have been recorded.",
        "The report cannot independently establish the completeness of "
        "opening balances, accounts receivable, accounts payable, inventory, "
        "loans, fixed assets, depreciation, accruals, or other supporting "
        "schedules unless those records are provided and validated.",
        "Bank statements alone are insufficient to establish complete "
        "financial statements. Supporting accounting records and "
        "reconciliations may be required.",
        "The cash flow presentation is based on available account mappings "
        "and has not been established as a complete IAS 7 direct-method or "
        "indirect-method statement.",
        "A qualified accounting or audit professional should review the "
        "statements, findings, supporting evidence, and conclusions before "
        "relying on this report.",
        "This report does not provide an independent auditor's opinion or "
        "assurance conclusion.",
    ]
    for limitation in limitations:
        story.append(Paragraph(
            "- " + _safe_text(limitation), styles["Body"]
        ))

    document.build(
        story,
        onFirstPage=_draw_page,
        onLaterPages=_draw_page,
    )
    return output.getvalue()
