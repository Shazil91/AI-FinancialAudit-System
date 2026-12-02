from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db
from app.models.audit_log import AuditLog
from app.models.auth import OrganizationMembership, User
from app.schemas.audit_log import (
    AuditLogItem,
    AuditLogListResponse,
)


router = APIRouter(
    prefix="/audit-trail",
    tags=["Audit Trail"],
)


def _verify_membership(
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


@router.get(
    "/{organization_id}",
    response_model=AuditLogListResponse,
)
def get_audit_trail(
    organization_id: UUID,
    action: str | None = Query(default=None, max_length=100),
    entity_type: str | None = Query(default=None, max_length=100),
    start_date: datetime | None = None,
    end_date: datetime | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _verify_membership(db, current_user, organization_id)

    if start_date and end_date and start_date > end_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Start date must be before end date.",
        )

    conditions = [
        AuditLog.organization_id == organization_id,
    ]

    if action:
        conditions.append(AuditLog.action == action)

    if entity_type:
        conditions.append(AuditLog.entity_type == entity_type)

    if start_date:
        conditions.append(AuditLog.created_at >= start_date)

    if end_date:
        conditions.append(AuditLog.created_at <= end_date)

    total = db.scalar(
        select(func.count(AuditLog.id)).where(*conditions)
    ) or 0

    rows = db.execute(
        select(AuditLog, User.email)
        .outerjoin(User, User.id == AuditLog.user_id)
        .where(*conditions)
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    items = []

    for log, user_email in rows:
        item = AuditLogItem.model_validate(log)
        item.user_email = user_email
        items.append(item)

    return AuditLogListResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
    )