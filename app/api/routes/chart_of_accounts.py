
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db
from app.models.accounting import Account
from app.models.auth import OrganizationMembership, User
from app.schemas.chart_of_accounts import AccountCreate, AccountResponse
from app.service.chart_of_account import (
    ChartOfAccountsError,
    create_account,
    get_account,
    list_accounts,
)


router = APIRouter(
    prefix="/organizations",
    tags=["Chart of Accounts"],
)


def _get_membership(
    db: Session,
    user: User,
    organization_id: UUID,
):
    membership = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.organization_id == organization_id,
        )
    )

    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this organization.",
        )

    return membership


def _require_admin(membership):
    if membership.role not in {"owner", "admin"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only organization owners and admins can create accounts.",
        )


@router.post(
    "/{organization_id}/accounts",
    response_model=AccountResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_organization_account(
    organization_id: UUID,
    request: AccountCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    membership = _get_membership(db, current_user, organization_id)
    _require_admin(membership)

    try:
        account = create_account(
            db,
            organization_id=organization_id,
            code=request.code,
            name=request.name,
            account_type=request.account_type,
            is_cash_equivalent=request.is_cash_equivalent,
            cash_flow_category=request.cash_flow_category,
            description=request.description,
        )

        db.commit()
        db.refresh(account)
        return account

    except ChartOfAccountsError as exc:
        db.rollback()
        message = str(exc)

        error_status = (
            status.HTTP_409_CONFLICT
            if "already exists" in message
            else status.HTTP_422_UNPROCESSABLE_ENTITY
        )

        raise HTTPException(
            status_code=error_status,
            detail=message,
        )

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The account conflicts with an existing account.",
        )

    except Exception:
        db.rollback()
        raise


@router.get(
    "/{organization_id}/accounts",
    response_model=list[AccountResponse],
)
def get_organization_accounts(
    organization_id: UUID,
    include_inactive: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _get_membership(db, current_user, organization_id)

    return list_accounts(
        db,
        organization_id=organization_id,
        include_inactive=include_inactive,
    )


@router.get(
    "/{organization_id}/accounts/{account_id}",
    response_model=AccountResponse,
)
def get_organization_account(
    organization_id: UUID,
    account_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _get_membership(db, current_user, organization_id)

    account = get_account(
        db,
        organization_id=organization_id,
        account_id=account_id,
    )

    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Account not found.",
        )

    return account
