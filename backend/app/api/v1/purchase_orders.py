import uuid
from asyncio import to_thread

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import utc_now
from app.core.deps import (
    FINANCIAL_ROLES,
    can_view_financials,
    get_current_user,
    get_db,
    require_roles,
)
from app.models.purchase_order import (
    OPEN_PO_STATUSES,
    POStatus,
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseOrderQueue,
)
from app.models.purchase_order_pdf_job import PdfJobStatus, PurchaseOrderPdfJob
from app.models.supplier import Supplier
from app.models.user import User, UserRole
from app.models.warehouse import Warehouse
from app.schemas.common import PaginatedResponse
from app.schemas.pdf_job import CreatePdfJob, PdfJobResponse
from app.schemas.purchase_order import (
    PurchaseOrderCloseRequest,
    PurchaseOrderCreate,
    PurchaseOrderReceiveRequest,
    PurchaseOrderResponse,
)
from app.services.pagination import ListSort, paginate
from app.services.pdf_export import render_purchase_order_pdf
from app.services.pdf_jobs import request_pdf_job, requested_jobs
from app.services.purchase_order import (
    close_purchase_order,
    create_purchase_order,
    edit_purchase_order,
    load_po,
    purchase_order_response,
    receive_purchase_order,
    transition_purchase_order,
)
from app.services.purchase_order_queue import purchase_order_queue_filter, purchase_order_queue_sort
from app.workers.tasks import enqueue_task

router = APIRouter(prefix="/purchase-orders", tags=["Purchase Orders"])
can_export_pdf = require_roles(*UserRole, company_roles=FINANCIAL_ROLES)


def _visible_order(order: PurchaseOrderResponse, user: User) -> PurchaseOrderResponse:
    if can_view_financials(user):
        return order
    return order.model_copy(
        update={
            "total_amount": None,
            "items": [
                item.model_copy(update={"unit_cost": None, "line_total": None})
                for item in order.items
            ],
        }
    )


@router.get("", response_model=PaginatedResponse[PurchaseOrderResponse])
async def list_purchase_orders(
    status_filter: POStatus | None = Query(default=None, alias="status"),
    open_only: bool = False,
    queue: PurchaseOrderQueue | None = None,
    warehouse_id: uuid.UUID | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    ordering: ListSort = Depends(),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    stmt = (
        select(PurchaseOrder)
        .join(PurchaseOrder.supplier)
        .join(PurchaseOrder.warehouse)
        .options(
            selectinload(PurchaseOrder.supplier),
            selectinload(PurchaseOrder.warehouse),
            selectinload(PurchaseOrder.items).selectinload(PurchaseOrderItem.product),
        )
    )
    if status_filter:
        stmt = stmt.where(PurchaseOrder.status == status_filter)
    if open_only:
        stmt = stmt.where(PurchaseOrder.status.in_(OPEN_PO_STATUSES))
    if warehouse_id:
        stmt = stmt.where(PurchaseOrder.warehouse_id == warehouse_id)
    if queue is not None:
        stmt = stmt.where(purchase_order_queue_filter(queue, utc_now().date()))

    total = (
        select(
            func.coalesce(func.sum(PurchaseOrderItem.unit_cost * PurchaseOrderItem.ordered_qty), 0)
        )
        .where(PurchaseOrderItem.purchase_order_id == PurchaseOrder.id)
        .correlate(PurchaseOrder)
        .scalar_subquery()
    )
    stmt = stmt.order_by(
        *ordering.order_by(
            {
                "po_number": PurchaseOrder.po_number,
                "supplier_name": Supplier.name,
                "warehouse_code": Warehouse.code,
                "status": PurchaseOrder.status,
                "total_amount": total,
                "expected_date": PurchaseOrder.expected_date,
                "created_at": PurchaseOrder.created_at,
            },
            default=purchase_order_queue_sort(queue)
            if queue
            else (PurchaseOrder.created_at.desc(),),
            tie_breakers=(PurchaseOrder.id.desc(),),
            restricted=() if can_view_financials(user) else ("total_amount",),
        )
    )
    page_data = await paginate(db, stmt, page=page, page_size=page_size, unique=True)
    page_data["items"] = [
        _visible_order(purchase_order_response(po), user) for po in page_data["items"]
    ]
    return page_data


@router.get("/{po_id}", response_model=PurchaseOrderResponse)
async def get_purchase_order(
    po_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> PurchaseOrderResponse:
    po = await load_po(db, po_id)
    return _visible_order(purchase_order_response(po), user)


@router.post("", response_model=PurchaseOrderResponse, status_code=status.HTTP_201_CREATED)
async def create_po(
    payload: PurchaseOrderCreate,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.PROCUREMENT)),
) -> PurchaseOrderResponse:
    po = await create_purchase_order(db, payload, actor)
    return purchase_order_response(po)


@router.put("/{po_id}", response_model=PurchaseOrderResponse)
async def edit_po(
    po_id: uuid.UUID,
    payload: PurchaseOrderCreate,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.PROCUREMENT)),
) -> PurchaseOrderResponse:
    po = await edit_purchase_order(db, po_id, payload, actor)
    return purchase_order_response(po)


@router.post("/{po_id}/submit", response_model=PurchaseOrderResponse)
async def submit_po(
    po_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.PROCUREMENT)),
) -> PurchaseOrderResponse:
    po = await transition_purchase_order(db, po_id, POStatus.SUBMITTED, actor)
    return purchase_order_response(po)


@router.post("/{po_id}/return-to-draft", response_model=PurchaseOrderResponse)
async def return_po_to_draft(
    po_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.PROCUREMENT)),
) -> PurchaseOrderResponse:
    po = await transition_purchase_order(db, po_id, POStatus.DRAFT, actor)
    return purchase_order_response(po)


@router.post("/{po_id}/approve", response_model=PurchaseOrderResponse)
async def approve_po(
    po_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.PROCUREMENT)),
) -> PurchaseOrderResponse:
    po = await transition_purchase_order(db, po_id, POStatus.APPROVED, actor)
    await enqueue_task("notify_po_approved", po.po_number, actor.email)
    return purchase_order_response(po)


@router.post("/{po_id}/receive", response_model=PurchaseOrderResponse)
async def receive_po(
    po_id: uuid.UUID,
    payload: PurchaseOrderReceiveRequest,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.WAREHOUSE)),
) -> PurchaseOrderResponse:
    result = await receive_purchase_order(db, po_id, payload, actor)
    await db.commit()
    return _visible_order(result, actor)


@router.post("/{po_id}/close-remaining", response_model=PurchaseOrderResponse)
async def close_po_remaining(
    po_id: uuid.UUID,
    payload: PurchaseOrderCloseRequest,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.PROCUREMENT)),
) -> PurchaseOrderResponse:
    po = await close_purchase_order(db, po_id, payload.reason, actor)
    return purchase_order_response(po)


@router.post("/{po_id}/cancel", response_model=PurchaseOrderResponse)
async def cancel_po(
    po_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_roles(UserRole.ADMIN, UserRole.PROCUREMENT)),
) -> PurchaseOrderResponse:
    po = await transition_purchase_order(db, po_id, POStatus.CANCELLED, actor)
    return purchase_order_response(po)


@router.get("/{po_id}/pdf")
async def download_po_pdf(
    po_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(can_export_pdf),
) -> Response:
    po = await load_po(db, po_id)
    pdf_bytes = await to_thread(render_purchase_order_pdf, po)
    return _pdf_response(pdf_bytes, po.po_number)


@router.post(
    "/{po_id}/pdf-jobs", status_code=status.HTTP_202_ACCEPTED, response_model=PdfJobResponse
)
async def create_pdf_job(
    po_id: uuid.UUID,
    payload: CreatePdfJob,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(can_export_pdf),
) -> PurchaseOrderPdfJob:
    return await request_pdf_job(db, po_id, actor.id, payload.request_key)


@router.get("/{po_id}/pdf-jobs", response_model=PdfJobResponse | None)
async def latest_pdf_job(
    po_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(can_export_pdf),
) -> PurchaseOrderPdfJob | None:
    return await db.scalar(
        requested_jobs(po_id, actor.id)
        .order_by(PurchaseOrderPdfJob.created_at.desc(), PurchaseOrderPdfJob.id.desc())
        .limit(1)
    )


@router.get("/{po_id}/pdf-jobs/{job_id}", response_model=PdfJobResponse)
async def pdf_job_status(
    po_id: uuid.UUID,
    job_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(can_export_pdf),
) -> PurchaseOrderPdfJob:
    job = await db.scalar(requested_jobs(po_id, actor.id).where(PurchaseOrderPdfJob.id == job_id))
    if job is None:
        raise HTTPException(status_code=404, detail="PDF job not found")
    return job


@router.get("/{po_id}/pdf-jobs/{job_id}/file")
async def download_queued_pdf(
    po_id: uuid.UUID,
    job_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(can_export_pdf),
) -> Response:
    row = (
        await db.execute(
            select(PurchaseOrderPdfJob.status, PurchaseOrderPdfJob.pdf, PurchaseOrder.po_number)
            .join(PurchaseOrder, PurchaseOrder.id == PurchaseOrderPdfJob.purchase_order_id)
            .where(
                PurchaseOrderPdfJob.purchase_order_id == po_id,
                PurchaseOrderPdfJob.id == job_id,
                PurchaseOrderPdfJob.requested_by == actor.id,
            )
        )
    ).one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="PDF job not found")
    if row.status != PdfJobStatus.READY or row.pdf is None:
        raise HTTPException(status_code=409, detail="PDF is not ready to download")
    return _pdf_response(row.pdf, row.po_number)


def _pdf_response(pdf: bytes, po_number: str) -> Response:
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{po_number}.pdf"',
            "Cache-Control": "no-store",
        },
    )
