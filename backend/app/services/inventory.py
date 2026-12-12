import uuid
from datetime import datetime

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import utc_now
from app.models.inventory import (
    MAX_STOCK_QUANTITY,
    InventoryBalance,
    InventoryMovement,
    MovementType,
)
from app.models.product import Product
from app.models.user import User
from app.models.warehouse import Warehouse
from app.services.audit import record_audit_log


async def _ensure_entities_exist(
    db: AsyncSession, *, warehouse_id: uuid.UUID, product_id: uuid.UUID
) -> tuple[Warehouse, Product]:
    wh = (
        await db.execute(select(Warehouse).where(Warehouse.id == warehouse_id))
    ).scalar_one_or_none()
    if wh is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Warehouse not found")
    prod = (await db.execute(select(Product).where(Product.id == product_id))).scalar_one_or_none()
    if prod is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
    return wh, prod


async def _lock_or_create_balance(
    db: AsyncSession, *, warehouse_id: uuid.UUID, product_id: uuid.UUID
) -> InventoryBalance:
    """Upsert an InventoryBalance row safely under concurrency, then acquire a row lock."""
    dialect_name = db.bind.dialect.name if db.bind is not None else "sqlite"
    values = {
        "id": uuid.uuid4(),
        "warehouse_id": warehouse_id,
        "product_id": product_id,
        "qty_on_hand": 0,
        "qty_reserved": 0,
    }
    if dialect_name == "postgresql":
        stmt = (
            pg_insert(InventoryBalance)
            .values(**values)
            .on_conflict_do_nothing(index_elements=["warehouse_id", "product_id"])
        )
    else:
        stmt = (
            sqlite_insert(InventoryBalance)
            .values(**values)
            .on_conflict_do_nothing(index_elements=["warehouse_id", "product_id"])
        )
    await db.execute(stmt)

    query = select(InventoryBalance).where(
        InventoryBalance.warehouse_id == warehouse_id,
        InventoryBalance.product_id == product_id,
    )
    if dialect_name == "postgresql":
        query = query.with_for_update()

    result = await db.execute(query)
    return result.scalar_one()


def _check_stock_capacity(warehouse: Warehouse, product: Product, qty_on_hand: int) -> None:
    if qty_on_hand > MAX_STOCK_QUANTITY:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Stock quantity limit reached for SKU {product.sku} at {warehouse.code}",
        )


async def apply_stock_movement(
    db: AsyncSession,
    *,
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    delta_qty: int,
    movement_type: MovementType,
    reference_type: str,
    reference_id: str | None,
    actor: User,
    notes: str | None = None,
    operation_id: uuid.UUID | None = None,
    created_at: datetime | None = None,
) -> InventoryMovement:
    """Apply a delta and append its ledger entry in the same transaction."""
    if delta_qty == 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Quantity delta cannot be zero",
        )

    warehouse, product = await _ensure_entities_exist(
        db, warehouse_id=warehouse_id, product_id=product_id
    )
    balance = await _lock_or_create_balance(db, warehouse_id=warehouse_id, product_id=product_id)

    if delta_qty < 0 and balance.qty_available + delta_qty < 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Insufficient available stock for SKU {product.sku}: "
                f"available={balance.qty_available}, requested={abs(delta_qty)}"
            ),
        )

    qty_on_hand = balance.qty_on_hand + delta_qty
    _check_stock_capacity(warehouse, product, qty_on_hand)
    balance.qty_on_hand = qty_on_hand
    movement = InventoryMovement(
        warehouse_id=warehouse_id,
        product_id=product_id,
        delta_qty=delta_qty,
        balance_after=balance.qty_on_hand,
        movement_type=movement_type,
        reference_type=reference_type,
        reference_id=reference_id,
        operation_id=operation_id,
        notes=notes,
        created_by=actor.id,
        created_at=created_at if created_at is not None else utc_now(),
    )
    db.add(movement)
    await db.flush()
    return movement


async def transfer_stock(
    db: AsyncSession,
    *,
    from_warehouse_id: uuid.UUID,
    to_warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    qty: int,
    actor: User,
    operation_id: uuid.UUID,
    notes: str | None = None,
) -> tuple[InventoryMovement, InventoryMovement]:
    """Transfer stock between two warehouses using deterministic lock ordering."""
    if from_warehouse_id == to_warehouse_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Source and destination warehouses must differ",
        )
    if qty <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Transfer quantity must be positive",
        )

    from_wh, product = await _ensure_entities_exist(
        db, warehouse_id=from_warehouse_id, product_id=product_id
    )
    to_wh, _ = await _ensure_entities_exist(db, warehouse_id=to_warehouse_id, product_id=product_id)

    # Acquire row locks in deterministic warehouse_id order to prevent cross-transfer deadlocks.
    balances: dict[uuid.UUID, InventoryBalance] = {}
    for wh_id in sorted([from_warehouse_id, to_warehouse_id], key=str):
        balances[wh_id] = await _lock_or_create_balance(
            db, warehouse_id=wh_id, product_id=product_id
        )

    src_balance = balances[from_warehouse_id]
    dst_balance = balances[to_warehouse_id]

    if src_balance.qty_available < qty:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Insufficient available stock in {from_wh.code} for {product.sku}: "
                f"available={src_balance.qty_available}, requested={qty}"
            ),
        )

    _check_stock_capacity(to_wh, product, dst_balance.qty_on_hand + qty)
    transfer_ref = str(operation_id)
    src_balance.qty_on_hand -= qty
    dst_balance.qty_on_hand += qty

    out_movement = InventoryMovement(
        warehouse_id=from_warehouse_id,
        product_id=product_id,
        delta_qty=-qty,
        balance_after=src_balance.qty_on_hand,
        movement_type=MovementType.TRANSFER_OUT,
        reference_type="transfer",
        reference_id=transfer_ref,
        operation_id=operation_id,
        notes=notes or f"Transfer to {to_wh.code}",
        created_by=actor.id,
    )
    in_movement = InventoryMovement(
        warehouse_id=to_warehouse_id,
        product_id=product_id,
        delta_qty=qty,
        balance_after=dst_balance.qty_on_hand,
        movement_type=MovementType.TRANSFER_IN,
        reference_type="transfer",
        reference_id=transfer_ref,
        operation_id=operation_id,
        notes=notes or f"Transfer from {from_wh.code}",
        created_by=actor.id,
    )
    db.add_all([out_movement, in_movement])
    record_audit_log(
        db,
        actor=actor,
        action="STOCK_TRANSFERRED",
        resource_type="inventory",
        resource_id=transfer_ref,
        operation_id=operation_id,
        changes={
            "sku": product.sku,
            "from": from_wh.code,
            "to": to_wh.code,
            "qty": qty,
        },
    )
    await db.flush()
    return out_movement, in_movement


async def reserve_stock(
    db: AsyncSession, *, warehouse_id: uuid.UUID, product_id: uuid.UUID, qty: int
) -> InventoryBalance:
    _, product = await _ensure_entities_exist(db, warehouse_id=warehouse_id, product_id=product_id)
    balance = await _lock_or_create_balance(db, warehouse_id=warehouse_id, product_id=product_id)
    if balance.qty_available < qty:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Insufficient stock for SKU {product.sku}. "
                f"Requested {qty} units, with {balance.qty_available} available."
            ),
        )
    balance.qty_reserved += qty
    await db.flush()
    return balance


async def release_reserved_stock(
    db: AsyncSession, *, warehouse_id: uuid.UUID, product_id: uuid.UUID, qty: int
) -> InventoryBalance:
    balance = await _lock_or_create_balance(db, warehouse_id=warehouse_id, product_id=product_id)
    balance.qty_reserved = max(0, balance.qty_reserved - qty)
    await db.flush()
    return balance


async def consume_reserved_stock(
    db: AsyncSession,
    *,
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    qty: int,
    reference_type: str,
    reference_id: str,
    actor: User,
    operation_id: uuid.UUID,
    notes: str | None = None,
) -> InventoryMovement:
    _, product = await _ensure_entities_exist(db, warehouse_id=warehouse_id, product_id=product_id)
    balance = await _lock_or_create_balance(db, warehouse_id=warehouse_id, product_id=product_id)
    if balance.qty_reserved < qty or balance.qty_on_hand < qty:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot ship {qty} of {product.sku}: reserved={balance.qty_reserved}",
        )
    balance.qty_reserved -= qty
    balance.qty_on_hand -= qty

    movement = InventoryMovement(
        warehouse_id=warehouse_id,
        product_id=product_id,
        delta_qty=-qty,
        balance_after=balance.qty_on_hand,
        movement_type=MovementType.SO_SHIPMENT,
        reference_type=reference_type,
        reference_id=reference_id,
        operation_id=operation_id,
        notes=notes,
        created_by=actor.id,
    )
    db.add(movement)
    await db.flush()
    return movement
