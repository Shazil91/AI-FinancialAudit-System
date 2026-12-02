
import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db
from app.models.auth import User, OrganizationMembership
from app.models.accounting import AccountingPeriod, Organization

from app.service.audit_analysis import (
    AuditAnalysisError,
    analyze_accounting_period,
)
from app.service.audit_explanation import (
    AuditExplanationError,
    explain_audit_findings,
)
from app.service.audit_report import generate_audit_report_pdf
from app.service.financial_analysis import (
    FinancialAnalysisError,
    analyze_financial_performance,
)
from app.service.financial_metrics import calculate_financial_metrics
from app.service.financial_statement import (
    FinancialStatementError,
    build_financial_statements,
)
from app.service.transaction_reconciliation_service import (
    reconcile_transaction_candidates,
)
from app.service.trial_balance import (
    TrialBalanceError,
    build_trial_balance,
)


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/audit-reports",
    tags=["Audit Reports"],
)


@router.get("/{period_id}")
def download_audit_report(
    period_id: UUID,
    organization_id: UUID = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # ---------------------------------------------------------
    # 1. Verify organization membership.
    # ---------------------------------------------------------

    membership = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.user_id == current_user.id,
            OrganizationMembership.organization_id == organization_id,
        )
    )

    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this organization.",
        )

    # ---------------------------------------------------------
    # 2. Verify accounting period ownership.
    # ---------------------------------------------------------

    period = db.scalar(
        select(AccountingPeriod).where(
            AccountingPeriod.id == period_id,
            AccountingPeriod.organization_id == organization_id,
        )
    )

    if period is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Accounting period not found.",
        )

    # ---------------------------------------------------------
    # 3. Retrieve organization.
    # ---------------------------------------------------------

    organization = db.scalar(
        select(Organization).where(
            Organization.id == organization_id
        )
    )

    if organization is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization not found.",
        )

    # ---------------------------------------------------------
    # 4. Build deterministic financial statements and findings.
    # ---------------------------------------------------------

    try:
        trial_balance = build_trial_balance(
            db,
            organization_id=organization_id,
            period_id=period_id,
        )

        statements = build_financial_statements(
            trial_balance,
            session=db,
        )

        audit_result = analyze_accounting_period(
            db,
            organization_id=organization_id,
            period_id=period_id,
        )

    except (
        TrialBalanceError,
        FinancialStatementError,
        AuditAnalysisError,
    ) as exc:
        logger.exception(
            "Could not build financial statements or audit findings "
            "for period %s",
            period_id,
        )

        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                "Financial audit report could not be generated "
                "from the available accounting data."
            ),
        ) from exc

    # ---------------------------------------------------------
    # 5. Calculate financial metrics using Python.
    # ---------------------------------------------------------

    try:
        financial_metrics = calculate_financial_metrics(
            statements,
            audit_result,
        )
    except Exception as exc:
        logger.exception(
            "Financial metrics calculation failed for period %s",
            period_id,
        )

        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Financial metrics could not be calculated.",
        ) from exc

    # ---------------------------------------------------------
    # 6. Run read-only transaction reconciliation.
    # ---------------------------------------------------------

    reconciliation = {
        "summary": {},
        "records_examined": 0,
        "bank_transactions_examined": 0,
        "comparison_transactions_examined": 0,
        "results": [],
        "limitations": [
            "Transaction reconciliation was unavailable for this report."
        ],
    }

    try:
        reconciliation = reconcile_transaction_candidates(
            db=db,
            organization_id=organization_id,
            start_date=statements.income_statement.period_start,
            end_date=statements.income_statement.period_end,
            tolerance_days=3,
            limit=5000,
        )

    except Exception:
        logger.exception(
            "Transaction reconciliation failed for period %s",
            period_id,
        )

    # ---------------------------------------------------------
    # 7. Generate existing AI explanations for individual findings.
    # ---------------------------------------------------------

    ai_explanations = ()

    try:
        ai_explanations = explain_audit_findings(
            audit_result.findings
        )
    except AuditExplanationError:
        logger.exception(
            "AI finding explanations unavailable for period %s",
            period_id,
        )

    # ---------------------------------------------------------
    # 8. Prepare bounded audit finding context for Gemini.
    # ---------------------------------------------------------

    audit_findings_for_ai = []

    for finding in audit_result.findings:
        severity = getattr(finding.severity, "value", finding.severity)

        audit_findings_for_ai.append({
            "finding_id": str(finding.finding_id),
            "severity": str(severity),
            "title": str(finding.title),
            "description": str(finding.description)[:1000],
            "recommendation": str(finding.recommendation)[:500],
        })

    # ---------------------------------------------------------
    # 9. Generate structured Gemini financial analysis.
    # ---------------------------------------------------------

    financial_analysis = None

    try:
        financial_analysis = analyze_financial_performance(
            financial_metrics=financial_metrics,
            reconciliation=reconciliation,
            audit_findings=audit_findings_for_ai,
        )

    except FinancialAnalysisError:
        logger.exception(
            "Gemini financial analysis unavailable for period %s",
            period_id,
        )

    # ---------------------------------------------------------
    # 10. Generate the comprehensive PDF.
    # ---------------------------------------------------------

    try:
        pdf_bytes = generate_audit_report_pdf(
            statements=statements,
            audit_result=audit_result,
            ai_explanations=ai_explanations,
            organization_name=organization.name,
            financial_metrics=financial_metrics,
            reconciliation=reconciliation,
            financial_analysis=financial_analysis,
        )

    except Exception as exc:
        logger.exception(
            "PDF generation failed for period %s",
            period_id,
        )

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The financial audit PDF could not be generated.",
        ) from exc

    filename = f"financial-audit-report-{period_id}.pdf"

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": (
                f'attachment; filename="{filename}"'
            ),
            "Content-Length": str(len(pdf_bytes)),
            "Cache-Control": "no-store",
        },
    )
