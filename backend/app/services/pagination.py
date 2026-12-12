from collections.abc import Mapping
from math import ceil
from typing import Any, Literal

from fastapi import HTTPException, Query
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession


class ListSort:
    def __init__(
        self,
        sort: str | None = Query(default=None, max_length=64),
        direction: Literal["asc", "desc"] = Query(default="asc"),
    ):
        self.field = sort
        self.direction = direction

    def order_by(
        self,
        fields: Mapping[str, Any],
        *,
        default: tuple[Any, ...],
        tie_breakers: tuple[Any, ...],
        restricted: tuple[str, ...] = (),
    ) -> tuple[Any, ...]:
        if self.field is None:
            return (*default, *tie_breakers)
        if self.field in restricted:
            raise HTTPException(status_code=403, detail="Access to this sort field is restricted")
        column = fields.get(self.field)
        if column is None:
            raise HTTPException(status_code=422, detail="Unsupported sort field")
        ordering = column.desc() if self.direction == "desc" else column.asc()
        return (ordering.nulls_last(), *tie_breakers)


async def paginate(
    db: AsyncSession,
    stmt: Select[Any],
    *,
    page: int = 1,
    page_size: int = 20,
    unique: bool = False,
) -> dict[str, Any]:
    """Execute a paginated query and return items + total metadata."""
    count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
    total = int((await db.execute(count_stmt)).scalar_one())

    offset = (page - 1) * page_size
    result = await db.execute(stmt.offset(offset).limit(page_size))
    scalars = result.unique().scalars() if unique else result.scalars()
    items = list(scalars.all())
    pages = max(1, ceil(total / page_size)) if total > 0 else 1

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
    }
