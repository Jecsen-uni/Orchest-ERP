import uuid
from decimal import Decimal
from typing import Any

from fastapi import HTTPException, status
from pydantic import BaseModel
from sqlalchemy import inspect, select
from sqlalchemy.ext.asyncio import AsyncSession


def _serialize_value(val: Any) -> Any:
    if isinstance(val, (uuid.UUID, Decimal)):
        return str(val)
    return val


async def get_or_404[TModel](
    db: AsyncSession, model: type[TModel], entity_id: uuid.UUID, label: str
) -> TModel:
    result = await db.execute(select(model).where(model.id == entity_id))  # type: ignore[attr-defined]
    instance = result.scalar_one_or_none()
    if instance is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{label} not found",
        )
    return instance


def apply_updates(instance: Any, payload: BaseModel) -> dict[str, dict[str, Any]]:
    """Apply non-unset fields from a Pydantic update schema and return a field-level diff."""
    updates = payload.model_dump(exclude_unset=True)
    columns = inspect(type(instance)).columns
    for field, value in updates.items():
        if value is None and not columns[field].nullable:
            raise HTTPException(status_code=422, detail=f"{field} cannot be null")
    changes: dict[str, dict[str, Any]] = {}
    for field, new_value in updates.items():
        old_value = getattr(instance, field)
        if old_value != new_value:
            changes[field] = {
                "before": _serialize_value(old_value),
                "after": _serialize_value(new_value),
            }
            setattr(instance, field, new_value)
    return changes
