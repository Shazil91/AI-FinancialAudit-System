from uuid import UUID
from typing import Any

from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog


def record_audit_event(
    db: Session,
    *,
    organization_id: UUID,
    user_id: UUID | None,
    action: str,
    entity_type: str,
    description: str,
    entity_id: str | None = None,
    event_metadata: dict[str, Any] | None = None,
) -> AuditLog:
    event = AuditLog(
        organization_id=organization_id,
        user_id=user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        description=description,
        event_metadata=event_metadata or {},
    )

    db.add(event)

    # The caller commits together with the action being recorded.
    return event