
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db
from app.models.auth import User, OrganizationMembership
from app.models.accounting import AccountingPeriod
from app.service.audit_analysis import (
    AuditAnalysisError,
    analyze_accounting_period,
)
from app.service.audit_explanation import (
    AuditExplanationError,
    explain_audit_findings,
)


router = APIRouter(
    prefix="/audit-analysis",
    tags=["Audit Analysis"],
)


@router.get("/{period_id}")
def get_audit_analysis(
    period_id: UUID,
    organization_id: UUID = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # 1. Verify organization membership.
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

    # 2. Verify that the period belongs to this organization.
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

    # 3. Run deterministic Python audit checks.
    try:
        result = analyze_accounting_period(
            db,
            organization_id=organization_id,
            period_id=period_id,
        )
    except AuditAnalysisError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Audit analysis could not be completed.",
        )

    # 4. Generate AI explanations without changing Python findings.
    ai_explanation_status = "completed"
    ai_explanations = []

    try:
        ai_explanations = explain_audit_findings(result.findings)
    except AuditExplanationError:
        # Deterministic findings remain available if Gemini fails.
        ai_explanation_status = "unavailable"

    # 5. Return deterministic findings and optional AI explanations.
    response = jsonable_encoder(result)

    response["ai_explanation_status"] = ai_explanation_status
    response["ai_explanations"] = jsonable_encoder(
        ai_explanations
    )

    return response
