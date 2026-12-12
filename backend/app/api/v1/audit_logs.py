import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import STOCK_HISTORY_ROLES, get_current_user, get_db
from app.models.audit_log import AuditLog
from app.models.user import User, UserRole
from app.schemas.audit_log import AuditLogResponse
from app.schemas.common import PaginatedResponse
from app.services.pagination import ListSort, paginate

router = APIRouter(prefix="/audit-logs", tags=["Audit Logs"])
STOCK_ACTIONS = ("STOCK_ADJUSTED", "STOCK_TRANSFERRED", "PO_ITEMS_RECEIVED", "SO_SHIPPED")


@router.get("", response_model=PaginatedResponse[AuditLogResponse])
async def list_audit_logs(
    resource_type: str | None = Query(default=None, max_length=64),
    resource_id: str | None = Query(default=None, max_length=64),
    operation_id: uuid.UUID | None = None,
    action: str | None = Query(default=None, max_length=64),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    ordering: ListSort = Depends(),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    stmt = select(AuditLog).order_by(
        *ordering.order_by(
            {
                "created_at": AuditLog.created_at,
                "actor_email": AuditLog.actor_email,
                "action": AuditLog.action,
                "resource_type": AuditLog.resource_type,
            },
            default=(AuditLog.created_at.desc(),),
            tie_breakers=(AuditLog.id.desc(),),
        )
    )
    if get_settings().is_company and user.role != UserRole.ADMIN:
        receipt_history = (
            resource_type == "purchase_order" and resource_id and action == "PO_ITEMS_RECEIVED"
        )
        if user.role not in STOCK_HISTORY_ROLES or not (operation_id or receipt_history):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Audit access is restricted"
            )
        stmt = stmt.where(AuditLog.action.in_(STOCK_ACTIONS))
    if resource_type:
        stmt = stmt.where(AuditLog.resource_type == resource_type)
    if resource_id:
        stmt = stmt.where(AuditLog.resource_id == resource_id)
    if operation_id:
        stmt = stmt.where(AuditLog.operation_id == operation_id)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    return await paginate(db, stmt, page=page, page_size=page_size)
