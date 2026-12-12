import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.deps import (
    FINANCIAL_ROLES,
    can_view_financials,
    get_current_user,
    get_db,
    require_roles,
)
from app.models.sales_order import SalesOrder, SalesOrderItem, SOStatus
from app.models.user import User, UserRole
from app.models.warehouse import Warehouse
from app.schemas.common import PaginatedResponse
from app.schemas.sales_order import SalesOrderCreate, SalesOrderResponse
from app.services.pagination import ListSort, paginate
from app.services.sales_order import (
    create_sales_order,
    edit_sales_order,
    load_so,
    sales_order_availability,
    sales_order_response,
    ship_sales_order,
    transition_sales_order,
)

router = APIRouter(prefix="/sales-orders", tags=["Sales Orders"])
manage_drafts = require_roles(*FINANCIAL_ROLES, UserRole.WAREHOUSE, company_roles=FINANCIAL_ROLES)


def _visible_order(order: SalesOrderResponse, user: User) -> SalesOrderResponse:
    if can_view_financials(user):
        return order
    return order.model_copy(
        update={
            "total_amount": None,
            "items": [
                item.model_copy(update={"unit_price": None, "line_total": None})
                for item in order.items
            ],
        }
    )


@router.get("", response_model=PaginatedResponse[SalesOrderResponse])
async def list_sales_orders(
    status_filter: SOStatus | None = Query(default=None, alias="status"),
    warehouse_id: uuid.UUID | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    ordering: ListSort = Depends(),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    stmt = (
        select(SalesOrder)
        .join(SalesOrder.warehouse)
        .options(
            selectinload(SalesOrder.warehouse),
            selectinload(SalesOrder.items).selectinload(SalesOrderItem.product),
        )
    )
    if status_filter:
        stmt = stmt.where(SalesOrder.status == status_filter)
    if warehouse_id:
        stmt = stmt.where(SalesOrder.warehouse_id == warehouse_id)

    total = (
        select(func.coalesce(func.sum(SalesOrderItem.unit_price * SalesOrderItem.qty), 0))
        .where(SalesOrderItem.sales_order_id == SalesOrder.id)
        .correlate(SalesOrder)
        .scalar_subquery()
    )
    stmt = stmt.order_by(
        *ordering.order_by(
            {
                "so_number": SalesOrder.so_number,
                "customer_name": SalesOrder.customer_name,
                "warehouse_code": Warehouse.code,
                "status": SalesOrder.status,
                "total_amount": total,
                "created_at": SalesOrder.created_at,
            },
            default=(SalesOrder.created_at.desc(),),
            tie_breakers=(SalesOrder.id.desc(),),
            restricted=() if can_view_financials(user) else ("total_amount",),
        )
    )
    page_data = await paginate(db, stmt, page=page, page_size=page_size, unique=True)
    page_data["items"] = [
        _visible_order(sales_order_response(so), user) for so in page_data["items"]
    ]
    return page_data


@router.get("/{so_id}", response_model=SalesOrderResponse)
async def get_sales_order(
    so_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> SalesOrderResponse:
    so = await load_so(db, so_id)
    return _visible_order(sales_order_response(so), user)


@router.post("", response_model=SalesOrderResponse, status_code=status.HTTP_201_CREATED)
async def create_so(
    payload: SalesOrderCreate,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(manage_drafts),
) -> SalesOrderResponse:
    so = await create_sales_order(db, payload, actor)
    return sales_order_response(so)


@router.get("/{so_id}/availability")
async def get_so_availability(
    so_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
) -> dict[uuid.UUID, int]:
    return await sales_order_availability(db, await load_so(db, so_id))


@router.put("/{so_id}", response_model=SalesOrderResponse)
async def edit_so(
    so_id: uuid.UUID,
    payload: SalesOrderCreate,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(manage_drafts),
) -> SalesOrderResponse:
    return sales_order_response(await edit_sales_order(db, so_id, payload, actor))


@router.post("/{so_id}/confirm", response_model=SalesOrderResponse)
async def confirm_so(
    so_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.PROCUREMENT, UserRole.WAREHOUSE)),
) -> SalesOrderResponse:
    so = await transition_sales_order(db, so_id, SOStatus.CONFIRMED, actor)
    return _visible_order(sales_order_response(so), actor)


@router.post("/{so_id}/ship", response_model=SalesOrderResponse)
async def ship_so(
    so_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.WAREHOUSE)),
) -> SalesOrderResponse:
    result = await ship_sales_order(db, so_id, actor)
    await db.commit()
    return _visible_order(result, actor)


@router.post("/{so_id}/cancel", response_model=SalesOrderResponse)
async def cancel_so(
    so_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.PROCUREMENT, UserRole.WAREHOUSE)),
) -> SalesOrderResponse:
    so = await transition_sales_order(db, so_id, SOStatus.CANCELLED, actor)
    return _visible_order(sales_order_response(so), actor)
