import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.inventory import InventoryBalance
from app.models.product import Product
from app.models.sales_order import SalesOrder, SalesOrderItem, SOStatus
from app.models.user import User
from app.models.warehouse import Warehouse
from app.schemas.sales_order import SalesOrderCreate, SalesOrderResponse, SOItemResponse
from app.services.audit import record_audit_log
from app.services.inventory import consume_reserved_stock, release_reserved_stock, reserve_stock
from app.services.purchase_order import _generate_order_number
from app.services.stock_operation import claim_stock_operation

SO_TRANSITIONS: dict[SOStatus, set[SOStatus]] = {
    SOStatus.DRAFT: {SOStatus.CONFIRMED, SOStatus.CANCELLED},
    SOStatus.CONFIRMED: {SOStatus.CANCELLED},
    SOStatus.SHIPPED: set(),
    SOStatus.CANCELLED: set(),
}


def sales_order_response(so: SalesOrder) -> SalesOrderResponse:
    items = [
        SOItemResponse(
            id=item.id,
            product_id=item.product_id,
            sku=item.product.sku,
            product_name=item.product.name,
            qty=item.qty,
            unit_price=item.unit_price,
            line_total=(item.unit_price * item.qty).quantize(Decimal("0.01")),
        )
        for item in so.items
    ]
    return SalesOrderResponse(
        id=so.id,
        so_number=so.so_number,
        warehouse_id=so.warehouse_id,
        warehouse_code=so.warehouse.code,
        warehouse_name=so.warehouse.name,
        customer_name=so.customer_name,
        customer_email=so.customer_email,
        status=so.status,
        notes=so.notes,
        total_amount=sum((i.line_total for i in items), Decimal("0.00")),
        created_by=so.created_by,
        shipped_at=so.shipped_at,
        created_at=so.created_at,
        updated_at=so.updated_at,
        items=items,
    )


async def load_so(db: AsyncSession, so_id: uuid.UUID, *, lock: bool = False) -> SalesOrder:
    stmt = (
        select(SalesOrder)
        .where(SalesOrder.id == so_id)
        .options(
            selectinload(SalesOrder.warehouse),
            selectinload(SalesOrder.items).selectinload(SalesOrderItem.product),
        )
    )
    if lock and db.bind is not None and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update()

    so = (await db.execute(stmt)).scalar_one_or_none()
    if so is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sales order not found")
    return so


async def sales_order_availability(db: AsyncSession, order: SalesOrder) -> dict[uuid.UUID, int]:
    product_ids = [item.product_id for item in order.items]
    stmt = select(
        InventoryBalance.product_id, InventoryBalance.qty_on_hand - InventoryBalance.qty_reserved
    ).where(
        InventoryBalance.warehouse_id == order.warehouse_id,
        InventoryBalance.product_id.in_(product_ids),
    )
    balances = await db.execute(stmt)
    available = {product_id: quantity for product_id, quantity in balances}
    return {product_id: available.get(product_id, 0) for product_id in product_ids}


def _require_active_catalog(warehouse: Warehouse, products: Iterable[Product]) -> None:
    if not warehouse.is_active:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Warehouse is inactive")
    for product in products:
        if not product.is_active:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail=f"SKU {product.sku} is archived"
            )


async def _draft_catalog(
    db: AsyncSession, payload: SalesOrderCreate
) -> tuple[Warehouse, dict[uuid.UUID, Product]]:
    warehouse = await db.get(Warehouse, payload.warehouse_id)
    if warehouse is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Warehouse not found")

    product_ids = {item.product_id for item in payload.items}
    if len(product_ids) != len(payload.items):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Duplicate product lines in a single Sales Order are not allowed",
        )
    products = {
        product.id: product
        for product in await db.scalars(select(Product).where(Product.id.in_(product_ids)))
    }
    for product_id in product_ids - products.keys():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Product {product_id} not found"
        )
    _require_active_catalog(warehouse, products.values())
    return warehouse, products


async def create_sales_order(
    db: AsyncSession, payload: SalesOrderCreate, actor: User
) -> SalesOrder:
    warehouse, products = await _draft_catalog(db, payload)
    so = SalesOrder(
        so_number=_generate_order_number("SO"),
        warehouse=warehouse,
        customer_name=payload.customer_name,
        customer_email=payload.customer_email,
        status=SOStatus.DRAFT,
        notes=payload.notes,
        created_by=actor.id,
    )
    for line in payload.items:
        so.items.append(
            SalesOrderItem(
                product=products[line.product_id], qty=line.qty, unit_price=line.unit_price
            )
        )

    db.add(so)
    await db.flush()
    record_audit_log(
        db,
        actor=actor,
        action="SO_CREATED",
        resource_type="sales_order",
        resource_id=so.id,
        changes={"so_number": so.so_number, "customer": so.customer_name},
    )
    await db.commit()
    return await load_so(db, so.id)


async def edit_sales_order(
    db: AsyncSession, so_id: uuid.UUID, payload: SalesOrderCreate, actor: User
) -> SalesOrder:
    so = await load_so(db, so_id, lock=True)
    if so.status != SOStatus.DRAFT:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Only drafts can be edited"
        )

    warehouse, products = await _draft_catalog(db, payload)
    changes = {}
    for field, value in payload.model_dump(exclude={"items"}).items():
        before = getattr(so, field)
        if before != value:
            changes[field] = {
                "before": str(before) if before is not None else None,
                "after": str(value) if value is not None else None,
            }
    old_items = {item.product_id: item for item in so.items}
    before_items = {
        str(item.product_id): {"qty": item.qty, "unit_price": str(item.unit_price)}
        for item in so.items
    }
    after_items = {
        str(line.product_id): {
            "qty": line.qty,
            "unit_price": str(line.unit_price.quantize(Decimal("0.01"))),
        }
        for line in payload.items
    }
    if before_items != after_items:
        changes["items"] = {"before": before_items, "after": after_items}
    if not changes:
        return so

    so.warehouse = warehouse
    so.customer_name = payload.customer_name
    so.customer_email = payload.customer_email
    so.notes = payload.notes
    items = []
    for line in payload.items:
        item = old_items.get(line.product_id) or SalesOrderItem(product=products[line.product_id])
        item.qty = line.qty
        item.unit_price = line.unit_price.quantize(Decimal("0.01"))
        items.append(item)
    so.items = items
    so.updated_at = datetime.now(UTC)
    record_audit_log(
        db,
        actor=actor,
        action="SO_DRAFT_EDITED",
        resource_type="sales_order",
        resource_id=so.id,
        changes={"so_number": so.so_number, **changes},
    )
    await db.commit()
    return so


async def transition_sales_order(
    db: AsyncSession, so_id: uuid.UUID, target_status: SOStatus, actor: User
) -> SalesOrder:
    so = await load_so(db, so_id, lock=True)
    allowed = SO_TRANSITIONS.get(so.status, set())
    if target_status not in allowed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Invalid SO transition from {so.status.value} to {target_status.value}",
        )

    prev_status = so.status
    # Deterministic product order prevents deadlocks across concurrent multi-line order locks.
    sorted_items = sorted(so.items, key=lambda item: str(item.product_id))

    if target_status == SOStatus.CONFIRMED:
        _require_active_catalog(so.warehouse, (item.product for item in sorted_items))
        for item in sorted_items:
            await reserve_stock(
                db, warehouse_id=so.warehouse_id, product_id=item.product_id, qty=item.qty
            )
    elif target_status == SOStatus.CANCELLED and prev_status == SOStatus.CONFIRMED:
        for item in sorted_items:
            await release_reserved_stock(
                db, warehouse_id=so.warehouse_id, product_id=item.product_id, qty=item.qty
            )

    so.status = target_status
    record_audit_log(
        db,
        actor=actor,
        action=f"SO_{target_status.value}",
        resource_type="sales_order",
        resource_id=so.id,
        changes={
            "so_number": so.so_number,
            "status": {"before": prev_status.value, "after": target_status.value},
        },
    )
    await db.commit()
    return await load_so(db, so.id)


async def ship_sales_order(
    db: AsyncSession,
    so_id: uuid.UUID,
    actor: User,
) -> SalesOrderResponse:
    # Orders ship in full, so the order ID is also the stable shipment key.
    operation = await claim_stock_operation(
        db,
        kind="so_shipment",
        key=str(so_id),
        actor_id=actor.id,
        request={"sales_order_id": str(so_id)},
    )
    if operation.result is not None:
        return SalesOrderResponse.model_validate(operation.result)

    so = await load_so(db, so_id, lock=True)
    if so.status == SOStatus.SHIPPED:
        # An order shipped before operation tracking already reached its terminal state.
        await db.delete(operation)
        return sales_order_response(so)
    if so.status != SOStatus.CONFIRMED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot ship a sales order with status {so.status.value}",
        )

    for item in sorted(so.items, key=lambda line: line.product_id):
        await consume_reserved_stock(
            db,
            warehouse_id=so.warehouse_id,
            product_id=item.product_id,
            qty=item.qty,
            reference_type="sales_order",
            reference_id=so.so_number,
            actor=actor,
            operation_id=operation.id,
            notes=f"Shipped to {so.customer_name} ({so.so_number})",
        )
    so.status = SOStatus.SHIPPED
    so.shipped_at = datetime.now(UTC)
    record_audit_log(
        db,
        actor=actor,
        action="SO_SHIPPED",
        resource_type="sales_order",
        resource_id=so.id,
        operation_id=operation.id,
        changes={
            "so_number": so.so_number,
            "status": {"before": SOStatus.CONFIRMED.value, "after": SOStatus.SHIPPED.value},
        },
    )
    await db.flush()
    result = sales_order_response(so)
    operation.result = result.model_dump(mode="json")
    return result
