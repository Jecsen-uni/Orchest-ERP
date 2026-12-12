from datetime import date

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.purchase_order import (
    RECEIVABLE_PO_STATUSES,
    POStatus,
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseOrderQueue,
)
from app.models.supplier import Supplier
from app.models.warehouse import Warehouse
from app.schemas.dashboard import PurchaseOrderQueueItem, PurchaseOrderQueueSummary


def purchase_order_queue_filter(queue: PurchaseOrderQueue, today: date):
    if queue == PurchaseOrderQueue.APPROVALS:
        return PurchaseOrder.status == POStatus.SUBMITTED
    receivable = PurchaseOrder.status.in_(RECEIVABLE_PO_STATUSES)
    if queue == PurchaseOrderQueue.OVERDUE:
        return and_(receivable, PurchaseOrder.expected_date < today)
    return receivable


def purchase_order_queue_sort(queue: PurchaseOrderQueue):
    if queue == PurchaseOrderQueue.APPROVALS:
        return (PurchaseOrder.updated_at.asc(),)
    return (PurchaseOrder.expected_date.asc().nulls_last(), PurchaseOrder.created_at.asc())


async def preview_purchase_order_queues(
    db: AsyncSession, today: date
) -> dict[PurchaseOrderQueue, PurchaseOrderQueueSummary]:
    remaining = (
        select(
            func.coalesce(
                func.sum(
                    PurchaseOrderItem.ordered_qty
                    - PurchaseOrderItem.received_qty
                    - PurchaseOrderItem.closed_qty
                ),
                0,
            )
        )
        .where(PurchaseOrderItem.purchase_order_id == PurchaseOrder.id)
        .scalar_subquery()
    )
    base = (
        select(
            PurchaseOrder.id,
            PurchaseOrder.po_number,
            Supplier.name.label("supplier_name"),
            Warehouse.code.label("warehouse_code"),
            PurchaseOrder.expected_date,
            remaining.label("qty_remaining"),
            func.count().over().label("queue_total"),
        )
        .select_from(PurchaseOrder)
        .join(PurchaseOrder.supplier)
        .join(PurchaseOrder.warehouse)
    )
    queues = {}
    for queue in PurchaseOrderQueue:
        stmt = (
            base.where(purchase_order_queue_filter(queue, today))
            .order_by(*purchase_order_queue_sort(queue), PurchaseOrder.id.desc())
            .limit(3)
        )
        rows = (await db.execute(stmt)).mappings().all()
        queues[queue] = PurchaseOrderQueueSummary(
            total=rows[0]["queue_total"] if rows else 0,
            items=[PurchaseOrderQueueItem.model_validate(row) for row in rows],
        )
    return queues
