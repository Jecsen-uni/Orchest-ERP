import uuid
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.stock_operation import StockOperation


async def claim_stock_operation(
    db: AsyncSession,
    *,
    kind: str,
    key: str | None,
    actor_id: uuid.UUID,
    request: dict[str, Any],
) -> StockOperation:
    """Claim a key before taking stock locks. A competing insert waits for commit or rollback."""
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    stmt = (
        insert(StockOperation)
        .values(id=uuid.uuid4(), kind=kind, idempotency_key=key, actor_id=actor_id, request=request)
        .on_conflict_do_nothing(index_elements=["kind", "idempotency_key"])
        .returning(StockOperation)
    )
    operation = (await db.scalars(stmt)).one_or_none()
    if operation is not None:
        return operation

    existing = (
        await db.scalars(
            select(StockOperation).where(
                StockOperation.kind == kind, StockOperation.idempotency_key == key
            )
        )
    ).one()
    if existing.request != request:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This idempotency key was already used for a different request.",
        )
    return existing
