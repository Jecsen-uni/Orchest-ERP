import logging
import uuid
from asyncio import to_thread
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_session_factory, utc_now
from app.models.purchase_order import PurchaseOrder
from app.models.purchase_order_pdf_job import PdfJobStatus, PurchaseOrderPdfJob
from app.services.pdf_export import render_purchase_order_pdf
from app.services.purchase_order import load_po

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 3
JOB_TIMEOUT_SECONDS = 90
LEASE = timedelta(seconds=120)
RETRY_DELAYS = (timedelta(seconds=10), timedelta(seconds=30))
ACTIVE = (PdfJobStatus.QUEUED, PdfJobStatus.RUNNING, PdfJobStatus.RETRYING)


def _due(now: datetime):
    return (PurchaseOrderPdfJob.status.in_(ACTIVE), PurchaseOrderPdfJob.run_after <= now)


def requested_jobs(order_id: uuid.UUID, user_id: uuid.UUID):
    return select(PurchaseOrderPdfJob).where(
        PurchaseOrderPdfJob.purchase_order_id == order_id,
        PurchaseOrderPdfJob.requested_by == user_id,
    )


async def request_pdf_job(
    db: AsyncSession, order_id: uuid.UUID, user_id: uuid.UUID, key: str
) -> PurchaseOrderPdfJob:
    if await db.scalar(select(PurchaseOrder.id).where(PurchaseOrder.id == order_id)) is None:
        raise HTTPException(status_code=404, detail="Purchase order not found")
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    await db.execute(
        insert(PurchaseOrderPdfJob)
        .values(
            purchase_order_id=order_id,
            requested_by=user_id,
            request_key=key,
            status=PdfJobStatus.QUEUED,
            attempts=0,
            run_after=utc_now(),
        )
        .on_conflict_do_nothing(index_elements=["purchase_order_id", "requested_by", "request_key"])
    )
    job = (
        await db.execute(
            requested_jobs(order_id, user_id).where(PurchaseOrderPdfJob.request_key == key)
        )
    ).scalar_one()
    await db.commit()
    return job


async def dispatchable_pdf_jobs(db: AsyncSession) -> list[tuple[uuid.UUID, int]]:
    now = utc_now()
    await db.execute(
        update(PurchaseOrderPdfJob)
        .where(*_due(now), PurchaseOrderPdfJob.attempts >= MAX_ATTEMPTS)
        .values(status=PdfJobStatus.FAILED)
    )
    due = await db.execute(
        select(PurchaseOrderPdfJob.id, PurchaseOrderPdfJob.attempts)
        .where(*_due(now), PurchaseOrderPdfJob.attempts < MAX_ATTEMPTS)
        .order_by(PurchaseOrderPdfJob.run_after, PurchaseOrderPdfJob.id)
        .limit(50)
    )
    await db.commit()
    return [(job_id, attempts + 1) for job_id, attempts in due]


async def generate_pdf_job(job_id: uuid.UUID, attempt: int) -> None:
    now = utc_now()
    async with async_session_factory() as db:
        order_id = await db.scalar(
            update(PurchaseOrderPdfJob)
            .where(
                PurchaseOrderPdfJob.id == job_id,
                PurchaseOrderPdfJob.attempts == attempt - 1,
                PurchaseOrderPdfJob.attempts < MAX_ATTEMPTS,
                *_due(now),
            )
            .values(status=PdfJobStatus.RUNNING, attempts=attempt, run_after=now + LEASE)
            .returning(PurchaseOrderPdfJob.purchase_order_id)
        )
        await db.commit()
    if order_id is None:
        return

    try:
        async with async_session_factory() as db:
            order = await load_po(db, order_id)
        pdf = await to_thread(render_purchase_order_pdf, order)
        values = {"status": PdfJobStatus.READY, "pdf": pdf}
    except Exception:
        logger.exception("Purchase order PDF job %s failed on attempt %d", job_id, attempt)
        if attempt >= MAX_ATTEMPTS:
            values = {"status": PdfJobStatus.FAILED}
        else:
            values = {
                "status": PdfJobStatus.RETRYING,
                "run_after": utc_now() + RETRY_DELAYS[attempt - 1],
            }

    # A delayed attempt cannot overwrite the result of a newer claim.
    async with async_session_factory() as db:
        await db.execute(
            update(PurchaseOrderPdfJob)
            .where(
                PurchaseOrderPdfJob.id == job_id,
                PurchaseOrderPdfJob.attempts == attempt,
                PurchaseOrderPdfJob.status == PdfJobStatus.RUNNING,
            )
            .values(**values)
        )
        await db.commit()
