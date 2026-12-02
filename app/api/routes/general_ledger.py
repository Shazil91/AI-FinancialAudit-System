
from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db
from app.models.auth import User, OrganizationMembership
from app.service.general_ledger import (
    GeneralLedgerError,
    build_general_ledger,
)


router = APIRouter(
    prefix="/general-ledger",
    tags=["General Ledger"],
)


@router.get("/{account_id}")
def get_general_ledger(
    account_id: UUID,
    organization_id: UUID = Query(...),
    start_date: date = Query(...),
    end_date: date = Query(...),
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

    # 2. Generate the account's General Ledger.
    try:
        report = build_general_ledger(
            db,
            organization_id=organization_id,
            account_id=account_id,
            start_date=start_date,
            end_date=end_date,
        )

    except GeneralLedgerError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        )

    # 3. Return JSON without modifying accounting records.
    return jsonable_encoder(report)
