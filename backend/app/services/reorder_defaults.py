import uuid
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.product import Product
from app.models.reorder_default import ProductReorderDefault
from app.models.supplier import Supplier
from app.models.user import User
from app.schemas.reorder_default import ReorderDefaultResponse, ReorderDefaultWrite
from app.services.audit import record_audit_log
from app.services.crud import get_or_404


def _response(default: ProductReorderDefault, supplier: Supplier) -> ReorderDefaultResponse:
    unit_cost = default.unit_cost.quantize(Decimal("0.01"))
    return ReorderDefaultResponse(
        product_id=default.product_id,
        supplier_id=supplier.id,
        supplier_name=supplier.name,
        supplier_is_active=supplier.is_active,
        quantity=default.quantity,
        unit_cost=unit_cost,
        line_total=unit_cost * default.quantity,
    )


def _terms(default: ProductReorderDefault) -> dict:
    return {
        "supplier_id": str(default.supplier_id),
        "quantity": default.quantity,
        "unit_cost": str(default.unit_cost.quantize(Decimal("0.01"))),
    }


async def _lock_product(db: AsyncSession, product_id: uuid.UUID) -> Product:
    # Serialize writes for the same SKU, including the first insertion.
    product = await db.scalar(select(Product).where(Product.id == product_id).with_for_update())
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return product


async def read_reorder_default(
    db: AsyncSession, product_id: uuid.UUID
) -> ReorderDefaultResponse | None:
    await get_or_404(db, Product, product_id, "Product")
    stmt = (
        select(ProductReorderDefault, Supplier)
        .join(Supplier, Supplier.id == ProductReorderDefault.supplier_id)
        .where(ProductReorderDefault.product_id == product_id)
    )
    entry = (await db.execute(stmt)).one_or_none()
    return _response(*entry) if entry else None


async def save_reorder_default(
    db: AsyncSession, product_id: uuid.UUID, payload: ReorderDefaultWrite, actor: User
) -> ReorderDefaultResponse:
    product = await _lock_product(db, product_id)
    if not product.is_active:
        raise HTTPException(
            status_code=409, detail="Activate this SKU before setting reorder defaults"
        )
    supplier = await db.scalar(
        select(Supplier).where(Supplier.id == payload.supplier_id).with_for_update(read=True)
    )
    if supplier is None:
        raise HTTPException(status_code=404, detail="Supplier not found")
    if not supplier.is_active:
        raise HTTPException(status_code=409, detail="Choose an active supplier")

    existing = await db.get(ProductReorderDefault, product_id)
    before = _terms(existing) if existing else None
    if existing:
        existing.supplier_id = payload.supplier_id
        existing.quantity = payload.quantity
        existing.unit_cost = payload.unit_cost
        default = existing
    else:
        default = ProductReorderDefault(product_id=product_id, **payload.model_dump())
        db.add(default)
    after = _terms(default)
    if before != after:
        record_audit_log(
            db,
            actor=actor,
            action="PRODUCT_REORDER_DEFAULT_SAVED",
            resource_type="product",
            resource_id=product_id,
            changes={"reorder_default": {"before": before, "after": after}},
        )
    result = _response(default, supplier)
    await db.commit()
    return result


async def remove_reorder_default(db: AsyncSession, product_id: uuid.UUID, actor: User) -> None:
    await _lock_product(db, product_id)
    existing = await db.get(ProductReorderDefault, product_id)
    if existing:
        record_audit_log(
            db,
            actor=actor,
            action="PRODUCT_REORDER_DEFAULT_REMOVED",
            resource_type="product",
            resource_id=product_id,
            changes={"reorder_default": {"before": _terms(existing), "after": None}},
        )
        await db.delete(existing)
    await db.commit()
