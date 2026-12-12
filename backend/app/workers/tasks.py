import logging
import uuid
from typing import Any

from arq import create_pool, cron
from arq.connections import RedisSettings
from arq.worker import func

from app.core.config import get_settings
from app.core.database import async_session_factory
from app.services.low_stock import low_stock_assignments
from app.services.pdf_jobs import JOB_TIMEOUT_SECONDS, dispatchable_pdf_jobs, generate_pdf_job

logger = logging.getLogger("erp.worker")


async def notify_po_approved(
    ctx: dict[str, Any], po_number: str, approver_email: str
) -> dict[str, str]:
    """Simulate dispatching a supplier PO email / webhook when a PO is approved."""
    logger.info(
        "PO %s approved by %s — dispatching supplier notification", po_number, approver_email
    )
    return {"po_number": po_number, "notified_by": approver_email}


async def check_low_stock_alerts(ctx: dict[str, Any]) -> int:
    """Periodic scan identifying SKUs below reorder_point across active warehouses."""
    async with async_session_factory() as db:
        alerts = (await db.execute(low_stock_assignments())).all()
        for alert in alerts:
            logger.warning(
                "LOW STOCK ALERT: SKU=%s Warehouse=%s Available=%d ReorderPoint=%d",
                alert.sku,
                alert.warehouse_code,
                alert.qty_available,
                alert.reorder_point,
            )
        return len(alerts)


async def enqueue_task(task_name: str, *args: Any) -> None:
    """Best-effort enqueue to Redis/ARQ so API calls never fail if worker/Redis is offline."""
    settings = get_settings()
    try:
        redis_cfg = RedisSettings.from_dsn(settings.REDIS_URL)
        redis_cfg.conn_retries = 0
        redis_cfg.conn_timeout = 1
        pool = await create_pool(redis_cfg)
        await pool.enqueue_job(task_name, *args)
        await pool.aclose()
    except Exception as exc:
        logger.debug("Skipping background enqueue (%s): %s", task_name, exc)


async def dispatch_purchase_order_pdfs(ctx: dict[str, Any]) -> None:
    async with async_session_factory() as db:
        jobs = await dispatchable_pdf_jobs(db)
    for job_id, attempt in jobs:
        await ctx["redis"].enqueue_job(
            "prepare_purchase_order_pdf",
            str(job_id),
            attempt,
            _job_id=f"po-pdf:{job_id}:{attempt}",
            _expires=300,
        )


async def prepare_purchase_order_pdf(ctx: dict[str, Any], job_id: str, attempt: int) -> None:
    await generate_pdf_job(uuid.UUID(job_id), attempt)


class WorkerSettings:
    functions = [
        notify_po_approved,
        check_low_stock_alerts,
        func(prepare_purchase_order_pdf, timeout=JOB_TIMEOUT_SECONDS, max_tries=1, keep_result=0),
    ]
    cron_jobs = [
        cron(check_low_stock_alerts, minute={0, 15, 30, 45}),
        cron(dispatch_purchase_order_pdfs, second=set(range(0, 60, 5)), run_at_startup=True),
    ]
    redis_settings = RedisSettings.from_dsn(get_settings().REDIS_URL)
