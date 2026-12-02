from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db
from app.models.accounting import Organization, AccountingPeriod
from app.models.auth import OrganizationMembership, User
from app.schemas.organization import (
    OrganizationCreate,
    OrganizationResponse,
    AccountingPeriodCreate,
    AccountingPeriodResponse,
)

from app.service.organization import (
    create_organization,
    create_accounting_period,
    close_accounting_period,
    OrganizationWorkflowError,
)
from app.service.audit_trail import record_audit_event

router = APIRouter(
    prefix="/organizations",
    tags=["Organizations"],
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
            detail="Only organization owners and admins can perform this action.",
        )


@router.post(
    "",
    response_model=OrganizationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_new_organization(
    request: OrganizationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        organization = create_organization(
            db,
            name=request.name,
            functional_currency=request.functional_currency,
        )

        # The creator automatically becomes the organization owner.
        membership = OrganizationMembership(
            user_id=current_user.id,
            organization_id=organization.id,
            role="owner",
        )

        db.add(membership)

        record_audit_event(
            db,
            organization_id=organization.id,
            user_id=current_user.id,
            action="organization_created",
            entity_type="organization",
            entity_id=str(organization.id),
            description="Organization created.",
            event_metadata={
                "organization_name": organization.name,
                "functional_currency": organization.functional_currency,
            },
        )

        db.commit()
        db.refresh(organization)

        return organization

    except OrganizationWorkflowError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        )

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Could not create the organization.",
        )

    except Exception:
        db.rollback()
        raise


@router.get(
    "",
    response_model=list[OrganizationResponse],
)
def list_my_organizations(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # Only return organizations the authenticated user belongs to.
    return db.scalars(
        select(Organization)
        .join(
            OrganizationMembership,
            OrganizationMembership.organization_id == Organization.id,
        )
        .where(OrganizationMembership.user_id == current_user.id)
        .order_by(Organization.name.asc())
    ).all()


@router.get(
    "/{organization_id}",
    response_model=OrganizationResponse,
)
def get_my_organization(
    organization_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _get_membership(db, current_user, organization_id)

    organization = db.get(Organization, organization_id)

    if organization is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization not found.",
        )

    return organization


@router.post(
    "/{organization_id}/periods",
    response_model=AccountingPeriodResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_period(
    organization_id: UUID,
    request: AccountingPeriodCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    membership = _get_membership(
        db, current_user, organization_id
    )
    _require_admin(membership)

    try:
        period = create_accounting_period(
            db,
            organization_id=organization_id,
            name=request.name,
            start_date=request.start_date,
            end_date=request.end_date,
        )

        record_audit_event(
            db,
            organization_id=organization_id,
            user_id=current_user.id,
            action="accounting_period_created",
            entity_type="accounting_period",
            entity_id=str(period.id),
            description="Accounting period created.",
            event_metadata={
                "period_name": period.name,
                "start_date": period.start_date.isoformat(),
                "end_date": period.end_date.isoformat(),
            },
        )

        db.commit()
        db.refresh(period)

        return period

    except OrganizationWorkflowError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        )

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Could not create the accounting period.",
        )

    except Exception:
        db.rollback()
        raise


@router.get(
    "/{organization_id}/periods",
    response_model=list[AccountingPeriodResponse],
)
def list_periods(
    organization_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _get_membership(db, current_user, organization_id)

    return db.scalars(
        select(AccountingPeriod)
        .where(
            AccountingPeriod.organization_id == organization_id
        )
        .order_by(AccountingPeriod.start_date.desc())
    ).all()


@router.post(
    "/{organization_id}/periods/{period_id}/close",
    response_model=AccountingPeriodResponse,
)
def close_period(
    organization_id: UUID,
    period_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    membership = _get_membership(
        db,
        current_user,
        organization_id,
    )
    _require_admin(membership)

    try:
        period = close_accounting_period(
            db,
            organization_id=organization_id,
            period_id=period_id,
        )

        db.commit()
        db.refresh(period)

        return period

    except OrganizationWorkflowError as exc:
        db.rollback()
        message = str(exc)

        error_status = (
            status.HTTP_409_CONFLICT
            if (
                "already closed" in message
                or "draft journal entries" in message
            )
            else status.HTTP_404_NOT_FOUND
        )

        raise HTTPException(
            status_code=error_status,
            detail=message,
        )

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Could not close the accounting period.",
        )

    except Exception:
        db.rollback()
        raise
