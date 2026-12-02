
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db
from app.models.auth import User, OrganizationMembership
from app.models.accounting import AccountingPeriod
from app.service.trial_balance import (
    TrialBalanceError,
    build_trial_balance,
)
from app.service.financial_statement import (
    FinancialStatementError,
    build_financial_statements,
)


router = APIRouter(
    prefix="/financial-statements",
    tags=["Financial Statements"],
)


@router.get("/{period_id}")
def get_financial_statements(
    period_id: UUID,
    organization_id: UUID = Query(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # 1. Verify that the user belongs to this organization.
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

    # 2. Verify that the accounting period belongs to this organization.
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

    # 3. Generate the Trial Balance from posted journal entries.
    try:
        trial_balance = build_trial_balance(
            db,
            organization_id=organization_id,
            period_id=period_id,
        )

        # 4. Generate the three financial statements.
        statements = build_financial_statements(
            trial_balance,
            session=db,
        )

    except (TrialBalanceError, FinancialStatementError):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Financial statements could not be generated. "
                   "Please check the accounting records.",
        )

    # 5. Convert dataclasses, Decimal, UUID and dates into JSON values.
    return jsonable_encoder(statements)
