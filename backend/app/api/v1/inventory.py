import csv
import io
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.sql import ColumnElement

from app.core.deps import (
    FINANCIAL_ROLES,
    can_view_financials,
    get_current_user,
    get_db,
    require_roles,
)
from app.models.inventory import InventoryBalance, InventoryMovement, MovementType
from app.models.product import Product
from app.models.user import User, UserRole
from app.models.warehouse import Warehouse
from app.schemas.common import PaginatedResponse
from app.schemas.inventory import (
    InventoryBalanceResponse,
    InventoryDiscrepancy,
    InventoryMovementResponse,
    StockAdjustmentRequest,
    StockTransferRequest,
)
from app.services.audit import record_audit_log
from app.services.inventory import apply_stock_movement, transfer_stock
from app.services.inventory_reconciliation import reconcile_inventory
from app.services.pagination import ListSort, paginate
from app.services.stock_operation import claim_stock_operation

router = APIRouter(prefix="/inventory", tags=["Inventory"])


def _to_balance_response(b: InventoryBalance, *, include_cost: bool) -> InventoryBalanceResponse:
    return InventoryBalanceResponse(
        id=b.id,
        warehouse_id=b.warehouse_id,
        warehouse_code=b.warehouse.code,
        warehouse_name=b.warehouse.name,
        product_id=b.product_id,
        sku=b.product.sku,
        product_name=b.product.name,
        category=b.product.category,
        unit_cost=b.product.unit_cost if include_cost else None,
        reorder_point=b.product.reorder_point,
        qty_on_hand=b.qty_on_hand,
        qty_reserved=b.qty_reserved,
        qty_available=b.qty_available,
        is_low_stock=b.qty_available <= b.product.reorder_point,
        updated_at=b.updated_at,
    )


def _to_movement_response(m: InventoryMovement) -> InventoryMovementResponse:
    return InventoryMovementResponse(
        id=m.id,
        warehouse_id=m.warehouse_id,
        warehouse_code=m.warehouse.code,
        product_id=m.product_id,
        sku=m.product.sku,
        product_name=m.product.name,
        delta_qty=m.delta_qty,
        balance_after=m.balance_after,
        movement_type=m.movement_type,
        reference_type=m.reference_type,
        reference_id=m.reference_id,
        operation_id=m.operation_id,
        notes=m.notes,
        created_by=m.created_by,
        actor_email=m.actor.email,
        created_at=m.created_at,
    )


def _balance_query(
    warehouse_id: uuid.UUID | None,
    low_stock_only: bool,
    search: str | None,
    ordering: ListSort,
    *,
    include_cost: bool,
):
    stmt = (
        select(InventoryBalance)
        .join(InventoryBalance.product)
        .join(InventoryBalance.warehouse)
        .options(selectinload(InventoryBalance.product), selectinload(InventoryBalance.warehouse))
    )
    if warehouse_id:
        stmt = stmt.where(InventoryBalance.warehouse_id == warehouse_id)
    if low_stock_only:
        stmt = stmt.where(
            (InventoryBalance.qty_on_hand - InventoryBalance.qty_reserved) <= Product.reorder_point
        )
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Product.sku.ilike(term),
                Product.name.ilike(term),
                Warehouse.code.ilike(term),
            )
        )

    available = InventoryBalance.qty_on_hand - InventoryBalance.qty_reserved
    return stmt.order_by(
        *ordering.order_by(
            {
                "warehouse_code": Warehouse.code,
                "sku": Product.sku,
                "qty_on_hand": InventoryBalance.qty_on_hand,
                "qty_reserved": InventoryBalance.qty_reserved,
                "qty_available": available,
                "is_low_stock": available <= Product.reorder_point,
                "value": Product.unit_cost * InventoryBalance.qty_on_hand,
            },
            default=(Warehouse.code.asc(), Product.sku.asc()),
            tie_breakers=(InventoryBalance.id.asc(),),
            restricted=() if include_cost else ("value",),
        )
    )


@router.get("/balances", response_model=PaginatedResponse[InventoryBalanceResponse])
async def list_balances(
    warehouse_id: uuid.UUID | None = None,
    low_stock_only: bool = False,
    search: str | None = Query(default=None, max_length=100),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    ordering: ListSort = Depends(),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    include_cost = can_view_financials(user)
    stmt = _balance_query(warehouse_id, low_stock_only, search, ordering, include_cost=include_cost)
    page_data = await paginate(db, stmt, page=page, page_size=page_size)
    page_data["items"] = [
        _to_balance_response(b, include_cost=include_cost) for b in page_data["items"]
    ]
    return page_data


@router.get("/movements", response_model=PaginatedResponse[InventoryMovementResponse])
async def list_movements(
    warehouse_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
    movement_type: MovementType | None = None,
    operation_id: uuid.UUID | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    ordering: ListSort = Depends(),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    stmt = (
        select(InventoryMovement)
        .join(InventoryMovement.warehouse)
        .join(InventoryMovement.product)
        .join(InventoryMovement.actor)
        .options(
            selectinload(InventoryMovement.warehouse),
            selectinload(InventoryMovement.product),
            selectinload(InventoryMovement.actor),
        )
    )
    if warehouse_id:
        stmt = stmt.where(InventoryMovement.warehouse_id == warehouse_id)
    if product_id:
        stmt = stmt.where(InventoryMovement.product_id == product_id)
    if movement_type:
        stmt = stmt.where(InventoryMovement.movement_type == movement_type)
    if operation_id:
        stmt = stmt.where(InventoryMovement.operation_id == operation_id)

    stmt = stmt.order_by(
        *ordering.order_by(
            {
                "created_at": InventoryMovement.created_at,
                "movement_type": InventoryMovement.movement_type,
                "warehouse_code": Warehouse.code,
                "sku": Product.sku,
                "delta_qty": InventoryMovement.delta_qty,
                "balance_after": InventoryMovement.balance_after,
                "reference_id": func.coalesce(
                    InventoryMovement.reference_id, InventoryMovement.reference_type
                ),
                "actor_email": User.email,
            },
            default=(InventoryMovement.created_at.desc(),),
            tie_breakers=(InventoryMovement.id.desc(),),
        )
    )
    page_data = await paginate(db, stmt, page=page, page_size=page_size)
    page_data["items"] = [_to_movement_response(m) for m in page_data["items"]]
    return page_data


@router.post(
    "/adjustments",
    response_model=InventoryMovementResponse,
    status_code=status.HTTP_201_CREATED,
)
async def adjust_stock(
    payload: StockAdjustmentRequest,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.WAREHOUSE)),
):
    operation = await claim_stock_operation(
        db,
        kind="adjustment",
        key=payload.idempotency_key,
        actor_id=actor.id,
        request=payload.model_dump(mode="json", exclude={"idempotency_key"}),
    )
    if operation.result is not None:
        return InventoryMovementResponse.model_validate(operation.result)

    movement = None
    if payload.idempotency_key is not None:
        movement = await db.scalar(
            select(InventoryMovement).where(
                InventoryMovement.idempotency_key == payload.idempotency_key,
                InventoryMovement.movement_type == MovementType.ADJUSTMENT,
            )
        )
        if movement is not None and (
            movement.warehouse_id != payload.warehouse_id
            or movement.product_id != payload.product_id
            or movement.delta_qty != payload.delta_qty
            or movement.notes != payload.notes
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This idempotency key was already used for a different adjustment.",
            )

    if movement is None:
        movement = await apply_stock_movement(
            db,
            warehouse_id=payload.warehouse_id,
            product_id=payload.product_id,
            delta_qty=payload.delta_qty,
            movement_type=MovementType.ADJUSTMENT,
            reference_type="manual_adjustment",
            reference_id=None,
            actor=actor,
            notes=payload.notes,
            operation_id=operation.id,
        )
        record_audit_log(
            db,
            actor=actor,
            action="STOCK_ADJUSTED",
            resource_type="inventory",
            resource_id=movement.id,
            operation_id=operation.id,
            changes={**operation.request, "balance_after": movement.balance_after},
        )
    loaded = (
        await db.execute(
            select(InventoryMovement)
            .where(InventoryMovement.id == movement.id)
            .options(
                selectinload(InventoryMovement.warehouse),
                selectinload(InventoryMovement.product),
                selectinload(InventoryMovement.actor),
            )
        )
    ).scalar_one()
    result = _to_movement_response(loaded)
    operation.result = result.model_dump(mode="json")
    await db.commit()
    return result


@router.post(
    "/transfers",
    response_model=list[InventoryMovementResponse],
    status_code=status.HTTP_201_CREATED,
)
async def create_transfer(
    payload: StockTransferRequest,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.WAREHOUSE)),
):
    operation = await claim_stock_operation(
        db,
        kind="transfer",
        key=payload.idempotency_key or None,
        actor_id=actor.id,
        request=payload.model_dump(mode="json", exclude={"idempotency_key"}),
    )
    if operation.result is not None:
        return [
            InventoryMovementResponse.model_validate(movement)
            for movement in operation.result["movements"]
        ]

    legacy = await _find_legacy_transfer(db, payload)
    if legacy:
        await db.delete(operation)
        await db.commit()
        return legacy

    out_m, in_m = await transfer_stock(
        db,
        from_warehouse_id=payload.from_warehouse_id,
        to_warehouse_id=payload.to_warehouse_id,
        product_id=payload.product_id,
        qty=payload.qty,
        actor=actor,
        notes=payload.notes,
        operation_id=operation.id,
    )
    result = await _load_transfer_movements(
        db,
        InventoryMovement.id.in_([out_m.id, in_m.id]),
    )
    operation.result = {"movements": [movement.model_dump(mode="json") for movement in result]}
    await db.commit()
    return result


async def _load_transfer_movements(
    db: AsyncSession,
    condition: ColumnElement[bool],
) -> list[InventoryMovementResponse]:
    stmt = (
        select(InventoryMovement)
        .where(condition)
        .options(
            selectinload(InventoryMovement.warehouse),
            selectinload(InventoryMovement.product),
            selectinload(InventoryMovement.actor),
        )
        .order_by(InventoryMovement.delta_qty.asc())
    )
    return [_to_movement_response(movement) for movement in await db.scalars(stmt)]


async def _find_legacy_transfer(
    db: AsyncSession,
    payload: StockTransferRequest,
) -> list[InventoryMovementResponse]:
    if not payload.idempotency_key:
        return []
    movements = await _load_transfer_movements(
        db,
        InventoryMovement.idempotency_key.in_(
            [f"{payload.idempotency_key}:out", f"{payload.idempotency_key}:in"]
        )
        & (InventoryMovement.reference_type == "transfer"),
    )
    if not movements:
        return []
    if len(movements) == 2:
        outgoing, incoming = movements
        notes_match = (
            outgoing.notes == incoming.notes == payload.notes
            if payload.notes
            else (outgoing.notes or "").startswith("Transfer to ")
            and (incoming.notes or "").startswith("Transfer from ")
        )
        if (
            outgoing.reference_id is not None
            and outgoing.reference_id == incoming.reference_id
            and outgoing.created_by == incoming.created_by
            and outgoing.movement_type == MovementType.TRANSFER_OUT
            and incoming.movement_type == MovementType.TRANSFER_IN
            and outgoing.product_id == incoming.product_id == payload.product_id
            and outgoing.warehouse_id == payload.from_warehouse_id
            and incoming.warehouse_id == payload.to_warehouse_id
            and outgoing.delta_qty == -payload.qty
            and incoming.delta_qty == payload.qty
            and notes_match
        ):
            return movements
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="This key belongs to an earlier transfer with different or incomplete details.",
    )


@router.get("/reconciliation", response_model=PaginatedResponse[InventoryDiscrepancy])
async def get_inventory_reconciliation(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    ordering: ListSort = Depends(),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_roles(UserRole.ADMIN, UserRole.WAREHOUSE)),
):
    return await reconcile_inventory(db, page=page, page_size=page_size, ordering=ordering)


def _csv_label(value: str) -> str:
    # Keep catalog text as a single literal cell when opened in a spreadsheet.
    if value.startswith(("\t", "\r", "\n")) or value.lstrip().startswith(
        ("=", "+", "-", "@", "＝", "＋", "－", "＠")
    ):
        return "'" + value
    return value


@router.get("/export.csv")
async def export_inventory_csv(
    warehouse_id: uuid.UUID | None = None,
    low_stock_only: bool = False,
    search: str | None = Query(default=None, max_length=100),
    ordering: ListSort = Depends(),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_roles(*UserRole, company_roles=FINANCIAL_ROLES)),
):
    stmt = _balance_query(warehouse_id, low_stock_only, search, ordering, include_cost=True)
    rows = (await db.execute(stmt)).scalars().all()

    buf = io.StringIO()
    writer = csv.writer(buf, quoting=csv.QUOTE_ALL)
    writer.writerow(
        [
            "Warehouse Code",
            "Warehouse Name",
            "SKU",
            "Product Name",
            "Category",
            "Qty On Hand",
            "Qty Reserved",
            "Qty Available",
            "Reorder Point",
            "Unit Cost (USD)",
            "Stock Status",
            "Inventory at Current Item Cost (USD)",
        ]
    )
    for b in rows:
        stock_status = "LOW STOCK" if b.qty_available <= b.product.reorder_point else "HEALTHY"
        writer.writerow(
            [
                _csv_label(b.warehouse.code),
                _csv_label(b.warehouse.name),
                _csv_label(b.product.sku),
                _csv_label(b.product.name),
                _csv_label(b.product.category),
                b.qty_on_hand,
                b.qty_reserved,
                b.qty_available,
                b.product.reorder_point,
                f"{b.product.unit_cost:.2f}",
                stock_status,
                f"{b.product.unit_cost * b.qty_on_hand:.2f}",
            ]
        )

    return Response(
        buf.getvalue().encode("utf-8-sig"),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=inventory-balances.csv"},
    )
