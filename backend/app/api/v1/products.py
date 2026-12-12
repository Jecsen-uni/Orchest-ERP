import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import (
    FINANCIAL_ROLES,
    can_view_financials,
    get_current_user,
    get_db,
    require_roles,
)
from app.models.product import Product
from app.models.user import User, UserRole
from app.schemas.common import PaginatedResponse
from app.schemas.product import ProductCreate, ProductResponse, ProductUpdate
from app.schemas.reorder_default import ReorderDefaultResponse, ReorderDefaultWrite
from app.services.audit import record_audit_log
from app.services.crud import apply_updates, get_or_404
from app.services.pagination import ListSort, paginate
from app.services.reorder_defaults import (
    read_reorder_default,
    remove_reorder_default,
    save_reorder_default,
)

router = APIRouter(prefix="/products", tags=["Products"])
edit_catalog = require_roles(*FINANCIAL_ROLES, UserRole.WAREHOUSE, company_roles=FINANCIAL_ROLES)
manage_reorder_defaults = require_roles(*FINANCIAL_ROLES)


def _product_response(product: Product, user: User) -> ProductResponse:
    result = ProductResponse.model_validate(product)
    return result if can_view_financials(user) else result.model_copy(update={"unit_cost": None})


@router.get("", response_model=PaginatedResponse[ProductResponse])
async def list_products(
    search: str | None = Query(default=None, max_length=100),
    category: str | None = Query(default=None, max_length=100),
    active_only: bool = False,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    ordering: ListSort = Depends(),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    stmt = select(Product)
    if active_only:
        stmt = stmt.where(Product.is_active.is_(True))
    if category:
        stmt = stmt.where(Product.category == category)
    if search and (term := search.strip()):
        stmt = stmt.where(
            or_(
                Product.sku.icontains(term, autoescape=True),
                Product.name.icontains(term, autoescape=True),
                Product.category.icontains(term, autoescape=True),
            )
        )
    stmt = stmt.order_by(
        *ordering.order_by(
            {
                "sku": Product.sku,
                "name": Product.name,
                "category": Product.category,
                "unit_cost": Product.unit_cost,
                "reorder_point": Product.reorder_point,
                "reorder_qty": Product.reorder_qty,
                "is_active": Product.is_active,
            },
            default=(Product.sku.asc(),),
            tie_breakers=(Product.id.asc(),),
            restricted=() if can_view_financials(user) else ("unit_cost",),
        )
    )
    page_data = await paginate(db, stmt, page=page, page_size=page_size)
    page_data["items"] = [_product_response(product, user) for product in page_data["items"]]
    return page_data


@router.get("/{product_id}", response_model=ProductResponse)
async def get_product(
    product_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ProductResponse:
    return _product_response(await get_or_404(db, Product, product_id, "Product"), user)


@router.get("/{product_id}/reorder-default", response_model=ReorderDefaultResponse | None)
async def get_product_reorder_default(
    product_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(manage_reorder_defaults),
) -> ReorderDefaultResponse | None:
    return await read_reorder_default(db, product_id)


@router.put("/{product_id}/reorder-default", response_model=ReorderDefaultResponse)
async def set_product_reorder_default(
    product_id: uuid.UUID,
    payload: ReorderDefaultWrite,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(manage_reorder_defaults),
) -> ReorderDefaultResponse:
    return await save_reorder_default(db, product_id, payload, actor)


@router.delete("/{product_id}/reorder-default", status_code=status.HTTP_204_NO_CONTENT)
async def delete_product_reorder_default(
    product_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(manage_reorder_defaults),
) -> None:
    await remove_reorder_default(db, product_id, actor)


@router.post("", response_model=ProductResponse, status_code=status.HTTP_201_CREATED)
async def create_product(
    payload: ProductCreate,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(edit_catalog),
) -> Product:
    existing = await db.execute(select(Product).where(Product.sku == payload.sku))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="SKU already exists")

    product = Product(**payload.model_dump())
    db.add(product)
    await db.flush()
    record_audit_log(
        db,
        actor=actor,
        action="PRODUCT_CREATED",
        resource_type="product",
        resource_id=product.id,
        changes={"sku": product.sku, "name": product.name},
    )
    await db.commit()
    await db.refresh(product)
    return product


@router.patch("/{product_id}", response_model=ProductResponse)
async def update_product(
    product_id: uuid.UUID,
    payload: ProductUpdate,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(edit_catalog),
) -> Product:
    product = await get_or_404(db, Product, product_id, "Product")
    changes = apply_updates(product, payload)
    if changes:
        record_audit_log(
            db,
            actor=actor,
            action="PRODUCT_UPDATED",
            resource_type="product",
            resource_id=product.id,
            changes=changes,
        )
        await db.commit()
        await db.refresh(product)
    return product
