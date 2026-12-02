from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db
from app.models.auth import OrganizationMembership, User
from app.schemas.transaction_reconciliation import (
    TransactionReconciliationReport,
)
from app.service.transaction_reconciliation_service import (
    reconcile_transaction_candidates,
)


router = APIRouter(
    prefix="/transaction-reconciliation",
    tags=["Transaction Reconciliation"],
)


@router.get(
    "",
    response_model=TransactionReconciliationReport,
    summary="Reconcile bank transactions against supporting records",
)
def get_transaction_reconciliation(
    organization_id: UUID = Query(...),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    tolerance_days: int = Query(default=3, ge=0, le=365),
    limit: int = Query(default=5000, ge=1, le=5000),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return a read-only reconciliation report for an authorized organization."""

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

    try:
        return reconcile_transaction_candidates(
            db=db,
            organization_id=organization_id,
            start_date=start_date,
            end_date=end_date,
            tolerance_days=tolerance_days,
            limit=limit,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
