import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.user import User


def record_audit_log(
    db: AsyncSession,
    *,
    actor: User | None,
    action: str,
    resource_type: str,
    resource_id: str | uuid.UUID,
    changes: dict[str, Any] | None = None,
    operation_id: uuid.UUID | None = None,
) -> AuditLog:
    """Attach an audit trail entry to the active database transaction."""
    entry = AuditLog(
        actor_id=actor.id if actor else None,
        actor_email=actor.email if actor else "system",
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id),
        operation_id=operation_id,
        changes=changes,
    )
    db.add(entry)
    return entry
