from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from math import ceil

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import can_view_financials, get_current_user, get_db
from app.models.inventory import InventoryBalance, InventoryMovement
from app.models.product import Product
from app.models.purchase_order import OPEN_PO_STATUSES, PurchaseOrder
from app.models.sales_order import SalesOrder, SOStatus
from app.models.user import User
from app.models.warehouse import Warehouse
from app.schemas.dashboard import DashboardSummaryResponse, LowStockItem, MovementTrendPoint
from app.services.low_stock import incoming_po_quantity, low_stock_assignments
from app.services.purchase_order_queue import preview_purchase_order_queues

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])
ALERTS_PER_PAGE = 10


@router.get("/summary", response_model=DashboardSummaryResponse)
async def get_dashboard_summary(
    low_stock_page: int = Query(1, ge=1),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> DashboardSummaryResponse:
    total_skus = int(
        (
            await db.execute(select(func.count(Product.id)).where(Product.is_active.is_(True)))
        ).scalar_one()
    )
    active_warehouses = int(
        (
            await db.execute(select(func.count(Warehouse.id)).where(Warehouse.is_active.is_(True)))
        ).scalar_one()
    )

    total_value = None
    if can_view_financials(user):
        stmt = select(
            func.coalesce(func.sum(InventoryBalance.qty_on_hand * Product.unit_cost), 0)
        ).join_from(InventoryBalance, Product, InventoryBalance.product_id == Product.id)
        total_value = Decimal(await db.scalar(stmt)).quantize(Decimal("0.01"))

    shortages = low_stock_assignments().subquery()
    low_stock_count = await db.scalar(select(func.count()).select_from(shortages))
    low_stock_pages = max(1, ceil(low_stock_count / ALERTS_PER_PAGE))
    low_stock_page = min(low_stock_page, low_stock_pages)
    alert_rows = await db.execute(
        select(shortages, incoming_po_quantity(shortages).label("qty_incoming"))
        .order_by(
            shortages.c.qty_available - shortages.c.reorder_point,
            shortages.c.warehouse_code,
            shortages.c.sku,
        )
        .limit(ALERTS_PER_PAGE)
        .offset((low_stock_page - 1) * ALERTS_PER_PAGE)
    )

    open_purchase_orders = int(
        (
            await db.execute(
                select(func.count(PurchaseOrder.id)).where(
                    PurchaseOrder.status.in_(OPEN_PO_STATUSES)
                )
            )
        ).scalar_one()
    )

    pending_so_statuses = [SOStatus.DRAFT, SOStatus.CONFIRMED]
    pending_sales_orders = int(
        (
            await db.execute(
                select(func.count(SalesOrder.id)).where(SalesOrder.status.in_(pending_so_statuses))
            )
        ).scalar_one()
    )

    # Movement trend for the last 14 days
    today = datetime.now(UTC).date()
    start_date = today - timedelta(days=13)
    start_dt = datetime.combine(start_date, datetime.min.time(), tzinfo=UTC)
    recent_movements = (
        (
            await db.execute(
                select(InventoryMovement).where(InventoryMovement.created_at >= start_dt)
            )
        )
        .scalars()
        .all()
    )

    daily_totals: dict[str, dict[str, int]] = defaultdict(lambda: {"in": 0, "out": 0})
    for m in recent_movements:
        day_key = m.created_at.strftime("%Y-%m-%d")
        if m.delta_qty > 0:
            daily_totals[day_key]["in"] += m.delta_qty
        else:
            daily_totals[day_key]["out"] += abs(m.delta_qty)

    trend = []
    for offset in range(14):
        day = (start_date + timedelta(days=offset)).isoformat()
        trend.append(
            MovementTrendPoint(
                date=day,
                inbound_qty=daily_totals[day]["in"],
                outbound_qty=daily_totals[day]["out"],
            )
        )

    return DashboardSummaryResponse(
        total_skus=total_skus,
        active_warehouses=active_warehouses,
        total_inventory_value=total_value,
        low_stock_count=low_stock_count,
        low_stock_page=low_stock_page,
        low_stock_pages=low_stock_pages,
        open_purchase_orders=open_purchase_orders,
        purchase_order_queues=await preview_purchase_order_queues(db, today),
        pending_sales_orders=pending_sales_orders,
        low_stock_items=[LowStockItem.model_validate(row) for row in alert_rows.mappings()],
        movement_trend=trend,
    )
