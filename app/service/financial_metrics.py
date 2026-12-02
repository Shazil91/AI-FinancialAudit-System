
from dataclasses import asdict, dataclass
from decimal import Decimal

from app.service.financial_statement import FinancialStatements
from app.service.audit_analysis import AuditAnalysisResult


ZERO = Decimal("0")


@dataclass(frozen=True)
class FinancialMetric:
    name: str
    value: Decimal | None
    status: str
    explanation: str


def _ratio(
    name: str,
    numerator: Decimal,
    denominator: Decimal,
    explanation: str,
) -> FinancialMetric:
    if denominator == ZERO:
        return FinancialMetric(
            name=name,
            value=None,
            status="not_calculable",
            explanation=(
                f"{explanation} The denominator is zero, "
                "so this ratio cannot be calculated."
            ),
        )

    return FinancialMetric(
        name=name,
        value=(numerator / denominator).quantize(
            Decimal("0.0001")
        ),
        status="calculated",
        explanation=explanation,
    )


def calculate_financial_metrics(
    statements: FinancialStatements,
    audit_result: AuditAnalysisResult,
) -> dict:
    """Calculate financial metrics using Python, never Gemini."""

    income = statements.income_statement
    position = statements.statement_of_financial_position
    cash_flow = statements.cash_flow_statement

    metrics = [
        _ratio(
            "net_profit_margin",
            income.net_income,
            income.total_revenue,
            "Net income divided by revenue.",
        ),
        _ratio(
            "liabilities_to_assets",
            position.total_liabilities,
            position.total_assets,
            "Total liabilities divided by total assets.",
        ),
        _ratio(
            "debt_to_equity",
            position.total_liabilities,
            position.total_equity,
            "Total liabilities divided by total equity. "
            "This uses total liabilities, not interest-bearing debt alone.",
        ),
    ]

    if cash_flow is not None:
        metrics.extend([
            _ratio(
                "operating_cash_flow_margin",
                cash_flow.operating_cash_flow,
                income.total_revenue,
                "Operating cash flow divided by revenue.",
            ),
            _ratio(
                "operating_cash_flow_to_net_income",
                cash_flow.operating_cash_flow,
                income.net_income,
                "Operating cash flow divided by net income.",
            ),
        ])

    return {
        "reporting_period": {
            "start": income.period_start.isoformat(),
            "end": income.period_end.isoformat(),
        },
        "income_statement": {
            "total_revenue": str(income.total_revenue),
            "total_expenses": str(income.total_expenses),
            "net_income": str(income.net_income),
        },
        "financial_position": {
            "total_assets": str(position.total_assets),
            "total_liabilities": str(position.total_liabilities),
            "total_equity": str(position.total_equity),
            "difference": str(position.difference),
            "is_balanced": position.is_balanced,
        },
        "cash_flow": (
            {
                "operating": str(cash_flow.operating_cash_flow),
                "investing": str(cash_flow.investing_cash_flow),
                "financing": str(cash_flow.financing_cash_flow),
                "unclassified": str(cash_flow.unclassified_cash_flow),
                "net_change": str(cash_flow.net_change_in_cash),
                "opening_cash": str(cash_flow.opening_cash_balance),
                "closing_cash": str(cash_flow.closing_cash_balance),
                "is_reconciled": cash_flow.is_reconciled,
                "unclassified_entries": list(
                    cash_flow.unclassified_entries
                ),
            }
            if cash_flow is not None
            else None
        ),
        "ratios": [
            {
                "name": metric.name,
                "value": (
                    str(metric.value)
                    if metric.value is not None
                    else None
                ),
                "status": metric.status,
                "explanation": metric.explanation,
            }
            for metric in metrics
        ],
        "audit_summary": {
            "entries_reviewed": getattr(audit_result, "entries_reviewed", 0),
            "posted_entries_reviewed": (
                getattr(audit_result, "posted_entries_reviewed", 0)
            ),
            "findings": getattr(audit_result, "summary", {}),
        },
    }
