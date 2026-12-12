import uuid
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.inventory import InventoryMovement, MovementType
from app.models.product import Product
from app.models.purchase_order import (
    RECEIVABLE_PO_STATUSES,
    POStatus,
    PurchaseOrder,
    PurchaseOrderItem,
)
from app.models.supplier import Supplier
from app.models.user import User
from app.models.warehouse import Warehouse
from app.schemas.purchase_order import (
    POItemResponse,
    PurchaseOrderCreate,
    PurchaseOrderReceiveRequest,
    PurchaseOrderResponse,
)
from app.services.audit import record_audit_log
from app.services.inventory import apply_stock_movement
from app.services.stock_operation import claim_stock_operation

PO_TRANSITIONS: dict[POStatus, set[POStatus]] = {
    POStatus.DRAFT: {POStatus.SUBMITTED, POStatus.CANCELLED},
    POStatus.SUBMITTED: {POStatus.DRAFT, POStatus.APPROVED, POStatus.CANCELLED},
    POStatus.APPROVED: {POStatus.CANCELLED},
}


def purchase_order_response(po: PurchaseOrder) -> PurchaseOrderResponse:
    items = [
        POItemResponse(
            id=item.id,
            product_id=item.product_id,
            sku=item.product.sku,
            product_name=item.product.name,
            ordered_qty=item.ordered_qty,
            received_qty=item.received_qty,
            closed_qty=item.closed_qty,
            unit_cost=item.unit_cost,
            line_total=(item.unit_cost * item.ordered_qty).quantize(Decimal("0.01")),
        )
        for item in po.items
    ]
    return PurchaseOrderResponse(
        id=po.id,
        po_number=po.po_number,
        supplier_id=po.supplier_id,
        supplier_name=po.supplier.name,
        warehouse_id=po.warehouse_id,
        warehouse_code=po.warehouse.code,
        warehouse_name=po.warehouse.name,
        status=po.status,
        expected_date=po.expected_date,
        notes=po.notes,
        close_reason=po.close_reason,
        total_amount=sum((i.line_total for i in items), Decimal("0.00")),
        created_by=po.created_by,
        approved_by=po.approved_by,
        approved_at=po.approved_at,
        created_at=po.created_at,
        updated_at=po.updated_at,
        items=items,
    )


def _generate_order_number(prefix: str) -> str:
    stamp = datetime.now(UTC).strftime("%Y%m%d")
    suffix = uuid.uuid4().hex[:6].upper()
    return f"{prefix}-{stamp}-{suffix}"


async def load_po(db: AsyncSession, po_id: uuid.UUID, *, lock: bool = False) -> PurchaseOrder:
    stmt = (
        select(PurchaseOrder)
        .where(PurchaseOrder.id == po_id)
        .execution_options(populate_existing=True)
        .options(
            selectinload(PurchaseOrder.supplier),
            selectinload(PurchaseOrder.warehouse),
            selectinload(PurchaseOrder.items).selectinload(PurchaseOrderItem.product),
        )
    )
    if lock and db.bind is not None and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update()

    po = (await db.execute(stmt)).scalar_one_or_none()
    if po is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Purchase order not found"
        )
    return po


async def _validate_active_catalog(
    db: AsyncSession, supplier_id: uuid.UUID, warehouse_id: uuid.UUID, product_ids: set[uuid.UUID]
) -> None:
    supplier = await db.get(
        Supplier, supplier_id, populate_existing=True, with_for_update={"read": True}
    )
    warehouse = await db.get(
        Warehouse, warehouse_id, populate_existing=True, with_for_update={"read": True}
    )
    for entity, label in ((supplier, "Supplier"), (warehouse, "Warehouse")):
        if entity is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{label} not found")
        if not entity.is_active:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"{label} is inactive")

    products = (
        await db.scalars(
            select(Product)
            .where(Product.id.in_(product_ids))
            .order_by(Product.id)
            .with_for_update(read=True)
            .execution_options(populate_existing=True)
        )
    ).all()
    if missing := product_ids - {product.id for product in products}:
        raise HTTPException(status_code=404, detail=f"Product {min(missing)} not found")
    for product in products:
        if not product.is_active:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail=f"SKU {product.sku} is archived"
            )


async def _validate_draft(db: AsyncSession, payload: PurchaseOrderCreate) -> None:
    product_ids = {line.product_id for line in payload.items}
    if len(product_ids) != len(payload.items):
        raise HTTPException(
            status_code=422,
            detail="Duplicate product lines in a single purchase order are not allowed",
        )
    await _validate_active_catalog(db, payload.supplier_id, payload.warehouse_id, product_ids)


async def create_purchase_order(
    db: AsyncSession, payload: PurchaseOrderCreate, actor: User
) -> PurchaseOrder:
    await _validate_draft(db, payload)
    po = PurchaseOrder(
        po_number=_generate_order_number("PO"),
        supplier_id=payload.supplier_id,
        warehouse_id=payload.warehouse_id,
        status=POStatus.DRAFT,
        expected_date=payload.expected_date,
        notes=payload.notes,
        created_by=actor.id,
        items=[PurchaseOrderItem(**line.model_dump()) for line in payload.items],
    )
    db.add(po)
    await db.flush()
    record_audit_log(
        db,
        actor=actor,
        action="PO_CREATED",
        resource_type="purchase_order",
        resource_id=po.id,
        changes={"po_number": po.po_number, "line_count": len(po.items)},
    )
    await db.commit()
    return await load_po(db, po.id)


async def edit_purchase_order(
    db: AsyncSession, po_id: uuid.UUID, payload: PurchaseOrderCreate, actor: User
) -> PurchaseOrder:
    po = await load_po(db, po_id, lock=True)
    if po.status != POStatus.DRAFT:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Only drafts can be edited"
        )

    await _validate_draft(db, payload)
    fields = payload.model_dump(exclude={"items"})
    changes = {}
    for name, value in payload.model_dump(mode="json", exclude={"items"}).items():
        before = getattr(po, name)
        before = str(before) if before is not None else None
        if before != value:
            changes[name] = {"before": before, "after": value}
    items = {item.product_id: item for item in po.items}
    before_lines = {
        str(item.product_id): {"ordered_qty": item.ordered_qty, "unit_cost": str(item.unit_cost)}
        for item in po.items
    }
    after_lines = {
        str(line.product_id): {
            "ordered_qty": line.ordered_qty,
            "unit_cost": str(line.unit_cost.quantize(Decimal("0.01"))),
        }
        for line in payload.items
    }
    if before_lines != after_lines:
        changes["items"] = {"before": before_lines, "after": after_lines}
    if not changes:
        return po

    for field, value in fields.items():
        setattr(po, field, value)
    edited_items = []
    for line in payload.items:
        item = items.get(line.product_id)
        if item is None:
            item = PurchaseOrderItem(product_id=line.product_id)
        item.ordered_qty = line.ordered_qty
        item.unit_cost = line.unit_cost
        edited_items.append(item)
    po.items = edited_items
    po.updated_at = datetime.now(UTC)
    record_audit_log(
        db,
        actor=actor,
        action="PO_DRAFT_EDITED",
        resource_type="purchase_order",
        resource_id=po.id,
        changes={"po_number": po.po_number, **changes},
    )
    await db.flush()
    result = await load_po(db, po.id)
    await db.commit()
    return result


async def transition_purchase_order(
    db: AsyncSession, po_id: uuid.UUID, target_status: POStatus, actor: User
) -> PurchaseOrder:
    po = await load_po(db, po_id, lock=True)
    allowed = PO_TRANSITIONS.get(po.status, set())
    if target_status not in allowed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Invalid PO transition from {po.status.value} to {target_status.value}",
        )

    if target_status in (POStatus.SUBMITTED, POStatus.APPROVED):
        await _validate_active_catalog(
            db, po.supplier_id, po.warehouse_id, {item.product_id for item in po.items}
        )

    prev_status = po.status
    po.status = target_status
    if target_status == POStatus.APPROVED:
        po.approved_by = actor.id
        po.approved_at = datetime.now(UTC)

    action = (
        "PO_RETURNED_TO_DRAFT" if target_status == POStatus.DRAFT else f"PO_{target_status.value}"
    )
    record_audit_log(
        db,
        actor=actor,
        action=action,
        resource_type="purchase_order",
        resource_id=po.id,
        changes={
            "po_number": po.po_number,
            "status": {"before": prev_status.value, "after": target_status.value},
        },
    )
    await db.commit()
    return await load_po(db, po.id)


async def receive_purchase_order(
    db: AsyncSession, po_id: uuid.UUID, payload: PurchaseOrderReceiveRequest, actor: User
) -> PurchaseOrderResponse:
    lines = sorted(payload.items, key=lambda line: line.product_id)
    if len({line.product_id for line in lines}) != len(lines):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A receipt must contain at most one line per product",
        )
    operation = await claim_stock_operation(
        db,
        kind="po_receipt",
        key=payload.idempotency_key,
        actor_id=actor.id,
        request={
            "purchase_order_id": str(po_id),
            "items": [line.model_dump(mode="json") for line in lines],
            "notes": payload.notes,
        },
    )
    if operation.result is not None:
        return PurchaseOrderResponse.model_validate(operation.result)

    if payload.idempotency_key is not None and await db.scalar(
        select(InventoryMovement.id)
        .where(
            InventoryMovement.movement_type == MovementType.PO_RECEIPT,
            InventoryMovement.idempotency_key.startswith(
                f"{payload.idempotency_key}:", autoescape=True
            ),
            func.length(InventoryMovement.idempotency_key) == len(payload.idempotency_key) + 37,
        )
        .limit(1)
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This key belongs to a receipt from before the upgrade. Check stock history.",
        )

    po = await load_po(db, po_id, lock=True)
    if po.status not in RECEIVABLE_PO_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot receive items when PO status is {po.status.value}",
        )

    items_by_product = {item.product_id: item for item in po.items}
    for line in lines:
        po_item = items_by_product.get(line.product_id)
        if po_item is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Product {line.product_id} is not on PO {po.po_number}",
            )
        remaining = po_item.ordered_qty - po_item.received_qty
        if line.qty_received > remaining:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Over-receipt rejected for SKU {po_item.product.sku}: "
                    f"remaining={remaining}, received={line.qty_received}"
                ),
            )

    received_summary: list[dict[str, str | int]] = []
    # Within this warehouse, take inventory locks in product ID order across all POs.
    for line in lines:
        po_item = items_by_product[line.product_id]
        po_item.received_qty += line.qty_received
        await apply_stock_movement(
            db,
            warehouse_id=po.warehouse_id,
            product_id=line.product_id,
            delta_qty=line.qty_received,
            movement_type=MovementType.PO_RECEIPT,
            reference_type="purchase_order",
            reference_id=po.po_number,
            actor=actor,
            notes=payload.notes or f"Receipt against {po.po_number}",
            operation_id=operation.id,
        )
        received_summary.append({"sku": po_item.product.sku, "qty": line.qty_received})

    prev_status = po.status
    all_received = all(item.received_qty == item.ordered_qty for item in po.items)
    po.status = POStatus.RECEIVED if all_received else POStatus.PARTIALLY_RECEIVED
    po.updated_at = datetime.now(UTC)

    record_audit_log(
        db,
        actor=actor,
        action="PO_ITEMS_RECEIVED",
        resource_type="purchase_order",
        resource_id=po.id,
        operation_id=operation.id,
        changes={
            "po_number": po.po_number,
            "status": {"before": prev_status.value, "after": po.status.value},
            "received": received_summary,
            "notes": payload.notes,
        },
    )
    await db.flush()
    result = purchase_order_response(po)
    operation.result = result.model_dump(mode="json")
    return result


async def close_purchase_order(
    db: AsyncSession, po_id: uuid.UUID, reason: str, actor: User
) -> PurchaseOrder:
    po = await load_po(db, po_id, lock=True)
    if po.status != POStatus.PARTIALLY_RECEIVED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only partially received purchase orders can have their remainder closed",
        )

    closed = []
    for item in po.items:
        item.closed_qty = item.ordered_qty - item.received_qty
        if item.closed_qty:
            closed.append({"sku": item.product.sku, "qty": item.closed_qty})
    po.status = POStatus.CLOSED
    po.close_reason = reason
    record_audit_log(
        db,
        actor=actor,
        action="PO_REMAINDER_CLOSED",
        resource_type="purchase_order",
        resource_id=po.id,
        changes={
            "po_number": po.po_number,
            "status": {"before": POStatus.PARTIALLY_RECEIVED.value, "after": POStatus.CLOSED.value},
            "closed": closed,
            "reason": reason,
        },
    )
    await db.commit()
    return await load_po(db, po.id)
