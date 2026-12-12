import asyncio
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import update

from app.core.database import utc_now
from app.models.purchase_order_pdf_job import PdfJobStatus, PurchaseOrderPdfJob
from app.services import pdf_jobs


async def purchase_order_path(client, buyer, catalog):
    response = await client.post(
        "/purchase-orders",
        headers=buyer,
        json={
            "supplier_id": str(catalog["supplier"].id),
            "warehouse_id": str(catalog["wh1"].id),
            "items": [
                {"product_id": str(catalog["product"].id), "ordered_qty": 2, "unit_cost": "30.00"}
            ],
        },
    )
    assert response.status_code == 201
    return f"/purchase-orders/{response.json()['id']}/pdf-jobs"


@pytest.mark.asyncio
async def test_pdf_job_request_is_deduplicated_and_only_the_requester_can_download(
    client,
    users,
    catalog,
    session_factory,
    monkeypatch,
):
    monkeypatch.setattr(pdf_jobs, "async_session_factory", session_factory)
    buyer = users["procurement"]["headers"]
    other = users["admin"]["headers"]
    path = await purchase_order_path(client, buyer, catalog)
    request = {"request_key": "same-pdf-request-for-retries"}
    first, replay = await asyncio.gather(
        client.post(path, headers=buyer, json=request),
        client.post(path, headers=buyer, json=request),
    )
    assert first.status_code == replay.status_code == 202
    job_id = uuid.UUID(first.json()["id"])
    assert replay.json()["id"] == str(job_id)
    assert first.json()["status"] == PdfJobStatus.QUEUED
    job_path = f"{path}/{job_id}"
    assert (await client.get(job_path + "/file", headers=buyer)).status_code == 409
    assert (await client.get(job_path, headers=other)).status_code == 404
    assert (await client.get(path, headers=other)).json() is None

    async with session_factory() as db:
        assert await pdf_jobs.dispatchable_pdf_jobs(db) == [(job_id, 1)]
    await asyncio.gather(pdf_jobs.generate_pdf_job(job_id, 1), pdf_jobs.generate_pdf_job(job_id, 1))
    job = (await client.get(path, headers=buyer)).json()
    assert job["status"] == PdfJobStatus.READY and job["attempts"] == 1
    result = await client.get(job_path + "/file", headers=buyer)
    assert result.status_code == 200 and result.content.startswith(b"%PDF-")
    assert result.headers["cache-control"] == "no-store"
    assert (await client.get(job_path + "/file", headers=other)).status_code == 404
    assert (await client.post(path, headers=buyer, json=request)).json()[
        "status"
    ] == PdfJobStatus.READY


@pytest.mark.asyncio
async def test_pdf_attempts_are_bounded_and_an_expired_claim_recovers(
    client,
    users,
    catalog,
    session_factory,
    monkeypatch,
):
    monkeypatch.setattr(pdf_jobs, "async_session_factory", session_factory)
    attempts = 0

    def fail(order):
        nonlocal attempts
        attempts += 1
        raise ValueError("Injected renderer error")

    monkeypatch.setattr(pdf_jobs, "render_purchase_order_pdf", fail)
    buyer = users["procurement"]["headers"]
    path = await purchase_order_path(client, buyer, catalog)
    request = await client.post(
        path, headers=buyer, json={"request_key": "expired-worker-lease-check"}
    )
    job_id = uuid.UUID(request.json()["id"])

    async def change_job(**fields):
        async with session_factory() as db:
            await db.execute(
                update(PurchaseOrderPdfJob).where(PurchaseOrderPdfJob.id == job_id).values(**fields)
            )
            await db.commit()

    # Simulate a worker dying after its first claim, before it wrote a result.
    await change_job(
        attempts=1, status=PdfJobStatus.RUNNING, run_after=utc_now() - timedelta(seconds=1)
    )
    async with session_factory() as db:
        assert await pdf_jobs.dispatchable_pdf_jobs(db) == [(job_id, 2)]
    await pdf_jobs.generate_pdf_job(job_id, 1)
    assert attempts == 0
    await pdf_jobs.generate_pdf_job(job_id, 2)
    assert (await client.get(path, headers=buyer)).json()["status"] == PdfJobStatus.RETRYING
    async with session_factory() as db:
        assert await pdf_jobs.dispatchable_pdf_jobs(db) == []
    await change_job(run_after=utc_now() - timedelta(seconds=1))
    await pdf_jobs.generate_pdf_job(job_id, 3)
    await pdf_jobs.generate_pdf_job(job_id, 4)
    job = (await client.get(path, headers=buyer)).json()
    assert job["status"] == PdfJobStatus.FAILED and job["attempts"] == 3
    assert attempts == 2
