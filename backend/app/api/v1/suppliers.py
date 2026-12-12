import sqlite3
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user, get_db, require_roles
from app.models.supplier import Supplier
from app.models.user import User, UserRole
from app.schemas.common import PaginatedResponse
from app.schemas.supplier import SupplierCreate, SupplierResponse, SupplierUpdate
from app.services.audit import record_audit_log
from app.services.crud import apply_updates, get_or_404
from app.services.pagination import ListSort, paginate

router = APIRouter(prefix="/suppliers", tags=["Suppliers"])


async def _flush_supplier(db: AsyncSession) -> None:
    try:
        await db.flush()
    except IntegrityError as exc:
        unique_violation = (
            getattr(exc.orig, "sqlstate", None) == "23505"
            or getattr(exc.orig, "sqlite_errorcode", None) == sqlite3.SQLITE_CONSTRAINT_UNIQUE
        )
        if not unique_violation:
            raise
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Supplier name already exists"
        ) from exc


@router.get("", response_model=PaginatedResponse[SupplierResponse])
async def list_suppliers(
    search: str | None = Query(default=None, max_length=100),
    active_only: bool = False,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    ordering: ListSort = Depends(),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    stmt = select(Supplier)
    if active_only:
        stmt = stmt.where(Supplier.is_active.is_(True))
    if search and (term := search.strip()):
        stmt = stmt.where(
            or_(
                Supplier.name.icontains(term, autoescape=True),
                Supplier.contact_name.icontains(term, autoescape=True),
                Supplier.contact_email.icontains(term, autoescape=True),
            )
        )
    stmt = stmt.order_by(
        *ordering.order_by(
            {
                "name": Supplier.name,
                "contact_name": Supplier.contact_name,
                "contact_email": Supplier.contact_email,
                "lead_time_days": Supplier.lead_time_days,
                "payment_terms": Supplier.payment_terms,
                "is_active": Supplier.is_active,
            },
            default=(Supplier.name.asc(),),
            tie_breakers=(Supplier.id.asc(),),
        )
    )
    return await paginate(db, stmt, page=page, page_size=page_size)


@router.get("/{supplier_id}", response_model=SupplierResponse)
async def get_supplier(
    supplier_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
) -> Supplier:
    return await get_or_404(db, Supplier, supplier_id, "Supplier")


@router.post("", response_model=SupplierResponse, status_code=status.HTTP_201_CREATED)
async def create_supplier(
    payload: SupplierCreate,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.PROCUREMENT)),
) -> Supplier:
    supplier = Supplier(**payload.model_dump())
    db.add(supplier)
    await _flush_supplier(db)
    record_audit_log(
        db,
        actor=actor,
        action="SUPPLIER_CREATED",
        resource_type="supplier",
        resource_id=supplier.id,
        changes={"name": supplier.name},
    )
    await db.commit()
    await db.refresh(supplier)
    return supplier


@router.patch("/{supplier_id}", response_model=SupplierResponse)
async def update_supplier(
    supplier_id: uuid.UUID,
    payload: SupplierUpdate,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.PROCUREMENT)),
) -> Supplier:
    supplier = await get_or_404(db, Supplier, supplier_id, "Supplier")
    changes = apply_updates(supplier, payload)
    if changes:
        await _flush_supplier(db)
        record_audit_log(
            db,
            actor=actor,
            action="SUPPLIER_UPDATED",
            resource_type="supplier",
            resource_id=supplier.id,
            changes=changes,
        )
        await db.commit()
        await db.refresh(supplier)
    return supplier
