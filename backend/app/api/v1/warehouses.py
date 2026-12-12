import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user, get_db, require_roles
from app.models.product import Product
from app.models.user import User, UserRole
from app.models.warehouse import Warehouse
from app.models.warehouse_sku import WarehouseSkuAssignment
from app.schemas.common import PaginatedResponse
from app.schemas.warehouse import (
    WarehouseCreate,
    WarehouseResponse,
    WarehouseSkuResponse,
    WarehouseUpdate,
)
from app.services.audit import record_audit_log
from app.services.crud import apply_updates, get_or_404
from app.services.pagination import ListSort, paginate

router = APIRouter(prefix="/warehouses", tags=["Warehouses"])
manage_assignments = require_roles(UserRole.ADMIN, UserRole.WAREHOUSE)


@router.get("", response_model=PaginatedResponse[WarehouseResponse])
async def list_warehouses(
    search: str | None = Query(default=None, max_length=100),
    active_only: bool = False,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    ordering: ListSort = Depends(),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    stmt = select(Warehouse)
    if active_only:
        stmt = stmt.where(Warehouse.is_active.is_(True))
    if search and (term := search.strip()):
        stmt = stmt.where(
            or_(
                Warehouse.code.icontains(term, autoescape=True),
                Warehouse.name.icontains(term, autoescape=True),
                Warehouse.location.icontains(term, autoescape=True),
            )
        )
    stmt = stmt.order_by(
        *ordering.order_by(
            {
                "code": Warehouse.code,
                "name": Warehouse.name,
                "location": Warehouse.location,
                "is_active": Warehouse.is_active,
                "created_at": Warehouse.created_at,
            },
            default=(Warehouse.code.asc(),),
            tie_breakers=(Warehouse.id.asc(),),
        )
    )
    return await paginate(db, stmt, page=page, page_size=page_size)


@router.get("/{warehouse_id}", response_model=WarehouseResponse)
async def get_warehouse(
    warehouse_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
) -> Warehouse:
    return await get_or_404(db, Warehouse, warehouse_id, "Warehouse")


@router.post("", response_model=WarehouseResponse, status_code=status.HTTP_201_CREATED)
async def create_warehouse(
    payload: WarehouseCreate,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.WAREHOUSE)),
) -> Warehouse:
    existing = await db.execute(select(Warehouse).where(Warehouse.code == payload.code))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Warehouse code exists")

    warehouse = Warehouse(**payload.model_dump())
    db.add(warehouse)
    await db.flush()
    record_audit_log(
        db,
        actor=actor,
        action="WAREHOUSE_CREATED",
        resource_type="warehouse",
        resource_id=warehouse.id,
        changes={"code": warehouse.code, "name": warehouse.name},
    )
    await db.commit()
    await db.refresh(warehouse)
    return warehouse


@router.get("/{warehouse_id}/skus", response_model=PaginatedResponse[WarehouseSkuResponse])
async def list_assigned_skus(
    warehouse_id: uuid.UUID,
    search: str | None = Query(None, max_length=100),
    page: int = Query(1, ge=1),
    page_size: int = Query(12, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    await get_or_404(db, Warehouse, warehouse_id, "Warehouse")
    stmt = (
        select(Product)
        .join(WarehouseSkuAssignment, WarehouseSkuAssignment.product_id == Product.id)
        .where(WarehouseSkuAssignment.warehouse_id == warehouse_id)
        .order_by(Product.sku, Product.id)
    )
    if search and (term := search.strip()):
        stmt = stmt.where(
            or_(
                Product.sku.icontains(term, autoescape=True),
                Product.name.icontains(term, autoescape=True),
            )
        )
    result = await paginate(db, stmt, page=page, page_size=page_size)
    result["items"] = [
        WarehouseSkuResponse(
            product_id=product.id,
            sku=product.sku,
            product_name=product.name,
            is_active=product.is_active,
        )
        for product in result["items"]
    ]
    return result


@router.put("/{warehouse_id}/skus/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
async def assign_sku(
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(manage_assignments),
) -> None:
    warehouse = await db.get(Warehouse, warehouse_id, with_for_update={"read": True})
    product = await db.get(Product, product_id, with_for_update={"read": True})
    if warehouse is None or product is None:
        raise HTTPException(
            status_code=404,
            detail="Warehouse not found" if warehouse is None else "Product not found",
        )
    if not warehouse.is_active or not product.is_active:
        raise HTTPException(status_code=409, detail="Choose an active warehouse and SKU")
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    stmt = (
        insert(WarehouseSkuAssignment)
        .values(warehouse_id=warehouse_id, product_id=product_id)
        .on_conflict_do_nothing(index_elements=["warehouse_id", "product_id"])
        .returning(WarehouseSkuAssignment.product_id)
    )
    if await db.scalar(stmt) is not None:
        record_audit_log(
            db,
            actor=actor,
            action="WAREHOUSE_SKU_ASSIGNED",
            resource_type="warehouse",
            resource_id=warehouse_id,
            changes={"product_id": str(product_id), "sku": product.sku},
        )
    await db.commit()


@router.delete("/{warehouse_id}/skus/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
async def unassign_sku(
    warehouse_id: uuid.UUID,
    product_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(manage_assignments),
) -> None:
    stmt = (
        delete(WarehouseSkuAssignment)
        .where(
            WarehouseSkuAssignment.warehouse_id == warehouse_id,
            WarehouseSkuAssignment.product_id == product_id,
        )
        .returning(WarehouseSkuAssignment.product_id)
    )
    if await db.scalar(stmt) is not None:
        record_audit_log(
            db,
            actor=actor,
            action="WAREHOUSE_SKU_UNASSIGNED",
            resource_type="warehouse",
            resource_id=warehouse_id,
            changes={"product_id": str(product_id)},
        )
    await db.commit()


@router.patch("/{warehouse_id}", response_model=WarehouseResponse)
async def update_warehouse(
    warehouse_id: uuid.UUID,
    payload: WarehouseUpdate,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.WAREHOUSE)),
) -> Warehouse:
    warehouse = await get_or_404(db, Warehouse, warehouse_id, "Warehouse")
    changes = apply_updates(warehouse, payload)
    if changes:
        record_audit_log(
            db,
            actor=actor,
            action="WAREHOUSE_UPDATED",
            resource_type="warehouse",
            resource_id=warehouse.id,
            changes=changes,
        )
        await db.commit()
        await db.refresh(warehouse)
    return warehouse
