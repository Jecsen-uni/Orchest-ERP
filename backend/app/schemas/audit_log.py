import uuid
from datetime import datetime
from typing import Any

from app.schemas.common import ORMBase


class AuditLogResponse(ORMBase):
    operation_id: uuid.UUID | None
    id: uuid.UUID
    actor_id: uuid.UUID | None
    actor_email: str
    action: str
    resource_type: str
    resource_id: str
    changes: dict[str, Any] | None
    created_at: datetime
