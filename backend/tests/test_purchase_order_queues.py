from datetime import timedelta
from decimal import Decimal

import pytest

from app.core.database import utc_now
from app.models.purchase_order import POStatus, PurchaseOrder, PurchaseOrderItem


@pytest.mark.asyncio
async def test_dashboard_previews_match_purchase_queue_filters(client, db_session, users, catalog):
    now = utc_now()
    samples = [
        ("OLD", POStatus.APPROVED, -4, 0, 0),
        ("PARTIAL", POStatus.PARTIALLY_RECEIVED, -3, 4, 0),
        ("LATE", POStatus.APPROVED, -2, 0, 0),
        ("FOURTH", POStatus.APPROVED, -1, 0, 0),
        ("TODAY", POStatus.APPROVED, 0, 0, 0),
        ("LATER", POStatus.APPROVED, 4, 0, 0),
        ("UNDATED", POStatus.APPROVED, None, 0, 0),
        ("SUBMITTED-OLDER", POStatus.SUBMITTED, None, 0, 0),
        ("SUBMITTED-NEWER", POStatus.SUBMITTED, -10, 0, 0),
        ("DRAFT", POStatus.DRAFT, -10, 0, 0),
        ("CLOSED", POStatus.CLOSED, -10, 4, 6),
        ("RECEIVED", POStatus.RECEIVED, -10, 10, 0),
        ("CANCELLED", POStatus.CANCELLED, -10, 0, 0),
    ]
    for index, (name, status, days, received, closed) in enumerate(samples):
        db_session.add(
            PurchaseOrder(
                po_number="PO-" + name,
                status=status,
                supplier_id=catalog["supplier"].id,
                warehouse_id=catalog["wh1"].id,
                created_by=users["procurement"]["user"].id,
                expected_date=None if days is None else now.date() + timedelta(days=days),
                updated_at=now + timedelta(seconds=index),
                items=[
                    PurchaseOrderItem(
                        product_id=catalog["product"].id,
                        ordered_qty=10,
                        received_qty=received,
                        closed_qty=closed,
                        unit_cost=Decimal("3.20"),
                    )
                ],
            )
        )
    await db_session.commit()

    viewer = users["viewer"]["headers"]
    response = await client.get("/dashboard/summary", headers=viewer)
    assert response.status_code == 200
    queues = response.json()["purchase_order_queues"]
    expected = {
        "overdue": ["OLD", "PARTIAL", "LATE", "FOURTH"],
        "approvals": ["SUBMITTED-OLDER", "SUBMITTED-NEWER"],
        "incoming": ["OLD", "PARTIAL", "LATE", "FOURTH", "TODAY", "LATER", "UNDATED"],
    }
    for queue, names in expected.items():
        numbers = ["PO-" + name for name in names]
        assert queues[queue]["total"] == len(numbers)
        preview = queues[queue]["items"]
        assert [item["po_number"] for item in preview] == numbers[:3]
        assert all("unit_cost" not in item and "total_amount" not in item for item in preview)
        full = await client.get("/purchase-orders", params={"queue": queue}, headers=viewer)
        assert full.status_code == 200
        assert [item["po_number"] for item in full.json()["items"]] == numbers

    assert queues["overdue"]["items"][1]["qty_remaining"] == 6
    page = await client.get(
        "/purchase-orders", params={"queue": "incoming", "page": 2, "page_size": 3}, headers=viewer
    )
    assert [item["po_number"] for item in page.json()["items"]] == [
        "PO-FOURTH",
        "PO-TODAY",
        "PO-LATER",
    ]
