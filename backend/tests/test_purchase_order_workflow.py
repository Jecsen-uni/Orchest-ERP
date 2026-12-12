import asyncio
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models.audit_log import AuditLog
from app.models.inventory import InventoryBalance, InventoryMovement, MovementType
from app.models.product import Product
from app.models.stock_operation import StockOperation


def draft_order(catalog, *products):
    return {
        "supplier_id": str(catalog["supplier"].id),
        "warehouse_id": str(catalog["wh1"].id),
        "items": [
            {"product_id": str(product.id), "ordered_qty": 30, "unit_cost": "4.50"}
            for product in products or (catalog["product"],)
        ],
    }


async def approve_order(client, headers, draft):
    order = await client.post("/purchase-orders", json=draft, headers=headers)
    assert order.status_code == 201, order.text
    path = f"/purchase-orders/{order.json()['id']}"
    for action in ("submit", "approve"):
        response = await client.post(f"{path}/{action}", headers=headers)
        assert response.status_code == 200, response.text
    return path


@pytest.mark.asyncio
async def test_concurrent_receipt_replays_the_original_result(client, users, catalog, db_session):
    buyer, receiver = (users[role]["headers"] for role in ("procurement", "warehouse"))
    path = await approve_order(client, buyer, draft_order(catalog))
    product_id = str(catalog["product"].id)
    request = {
        "items": [{"product_id": product_id, "qty_received": 12}],
        "idempotency_key": "r" * 128,
    }

    async def receive(payload):
        return await client.post(f"{path}/receive", headers=receiver, json=payload)

    first, second = await asyncio.gather(receive(request), receive(request))
    assert first.status_code == second.status_code == 200, (first.text, second.text)
    assert first.json() == second.json()
    assert first.json()["items"][0]["received_qty"] == 12
    changed = {**request, "items": [{"product_id": product_id, "qty_received": 13}]}
    conflict = await receive(changed)
    assert conflict.status_code == 409
    assert "key" in conflict.json()["detail"]

    other = await approve_order(client, buyer, draft_order(catalog))
    assert (
        await client.post(f"{other}/receive", headers=receiver, json=request)
    ).status_code == 409

    current = await client.get(path, headers=receiver)
    assert current.json()["items"][0]["received_qty"] == 12
    assert (await db_session.scalar(select(InventoryBalance))).qty_on_hand == 12
    movement = (await db_session.scalars(select(InventoryMovement))).one()
    event = (
        await db_session.scalars(select(AuditLog).where(AuditLog.action == "PO_ITEMS_RECEIVED"))
    ).one()
    operation = (await db_session.scalars(select(StockOperation))).one()
    assert movement.delta_qty == 12
    assert movement.operation_id == event.operation_id == operation.id
    actor_id = users["warehouse"]["user"].id
    assert movement.created_by == event.actor_id == operation.actor_id == actor_id
    assert movement.reference_id == first.json()["po_number"]
    assert operation.result == first.json()

    final = await receive(
        {
            "items": [{"product_id": product_id, "qty_received": 18}],
            "idempotency_key": "finish",
        }
    )
    assert final.json()["status"] == "RECEIVED"
    assert (await receive(request)).json() == first.json()
    assert (await client.get(path, headers=receiver)).json()["items"][0]["received_qty"] == 30


@pytest.mark.asyncio
async def test_failed_multiline_receipt_can_retry_and_reordering_lines_is_safe(
    client,
    users,
    catalog,
    db_session,
):
    buyer, receiver = (users[role]["headers"] for role in ("procurement", "warehouse"))
    second = Product(sku="SKU-SECOND", name="Second", category="Test", unit_cost=Decimal("1.00"))
    db_session.add(second)
    await db_session.commit()
    path = await approve_order(client, buyer, draft_order(catalog, catalog["product"], second))
    line_a, line_b = sorted((catalog["product"].id, second.id))
    items = [
        {"product_id": str(line_a), "qty_received": 5},
        {"product_id": str(line_b), "qty_received": 31},
    ]

    async def receive(lines):
        return await client.post(
            f"{path}/receive",
            headers=receiver,
            json={"items": lines, "idempotency_key": "multiline"},
        )

    assert (await receive(items)).status_code == 409
    po = (await client.get(path, headers=buyer)).json()
    assert po["status"] == "APPROVED"
    assert all(line["received_qty"] == 0 for line in po["items"])
    assert not (await db_session.scalars(select(InventoryBalance))).all()
    assert not (await db_session.scalars(select(InventoryMovement))).all()
    assert not (await db_session.scalars(select(StockOperation))).all()
    assert not (
        await db_session.scalars(select(AuditLog).where(AuditLog.action == "PO_ITEMS_RECEIVED"))
    ).all()

    assert (await receive([items[0], items[0]])).status_code == 422
    items[1]["qty_received"] = 7
    applied = await receive(items)
    assert applied.status_code == 200, applied.text
    assert (await receive(list(reversed(items)))).json() == applied.json()
    moves = (await db_session.scalars(select(InventoryMovement))).all()
    assert {move.delta_qty for move in moves} == {5, 7}
    assert len({move.operation_id for move in moves}) == 1


@pytest.mark.asyncio
async def test_overlapping_receipts_lock_skus_in_the_same_order(client, users, catalog, db_session):
    buyer, receiver = (users[role]["headers"] for role in ("procurement", "warehouse"))
    second = Product(sku="SKU-SECOND", name="Second", category="Test", unit_cost=Decimal("1.00"))
    db_session.add(second)
    await db_session.commit()
    first_po = await approve_order(client, buyer, draft_order(catalog, catalog["product"], second))
    second_po = await approve_order(client, buyer, draft_order(catalog, second, catalog["product"]))
    items = [
        {"product_id": str(product.id), "qty_received": 12}
        for product in (catalog["product"], second)
    ]

    first, other = await asyncio.gather(
        client.post(
            f"{first_po}/receive",
            headers=receiver,
            json={"items": items, "idempotency_key": "first-dock-delivery"},
        ),
        client.post(
            f"{second_po}/receive",
            headers=receiver,
            json={"items": list(reversed(items)), "idempotency_key": "second-dock-delivery"},
        ),
    )
    assert first.status_code == other.status_code == 200, (first.text, other.text)
    balances = (await db_session.scalars(select(InventoryBalance))).all()
    assert len(balances) == 2
    assert all(balance.qty_on_hand == 24 for balance in balances)


@pytest.mark.asyncio
async def test_edit_return_receive_and_close_purchase_order(client, users, catalog, db_session):
    buyer, receiver = (users[role]["headers"] for role in ("procurement", "warehouse"))
    request = draft_order(catalog)
    created = await client.post("/purchase-orders", headers=buyer, json=request)
    assert created.status_code == 201
    order_id = created.json()["id"]
    path = f"/purchase-orders/{order_id}"
    assert (await client.post(f"{path}/submit", headers=buyer)).status_code == 200
    assert (await client.put(path, headers=buyer, json=request)).status_code == 409
    returned = await client.post(f"{path}/return-to-draft", headers=buyer)
    assert returned.json()["status"] == "DRAFT"
    request["items"][0]["ordered_qty"] = 100
    assert (await client.put(path, headers=receiver, json=request)).status_code == 403
    edited = await client.put(path, headers=buyer, json=request)
    assert edited.status_code == 200, edited.text
    assert edited.json()["items"][0]["id"] == created.json()["items"][0]["id"]
    assert edited.json()["items"][0]["ordered_qty"] == 100
    assert (await client.post(f"{path}/submit", headers=buyer)).status_code == 200
    assert (await client.post(f"{path}/approve", headers=buyer)).status_code == 200

    receipt = {
        "items": [{"product_id": str(catalog["product"].id), "qty_received": 60}],
        "idempotency_key": "delivery-1",
    }
    partial = await client.post(f"{path}/receive", headers=receiver, json=receipt)
    assert partial.json()["status"] == "PARTIALLY_RECEIVED"
    closure = {"reason": " Supplier discontinued the remaining units. "}
    assert (
        await client.post(f"{path}/close-remaining", headers=receiver, json=closure)
    ).status_code == 403
    assert (
        await client.post(f"{path}/close-remaining", headers=buyer, json={"reason": "  "})
    ).status_code == 422
    closed = await client.post(f"{path}/close-remaining", headers=buyer, json=closure)
    assert closed.status_code == 200, closed.text
    assert closed.json()["status"] == "CLOSED"
    assert closed.json()["items"][0]["received_qty"] == 60
    assert closed.json()["items"][0]["closed_qty"] == 40
    assert closed.json()["close_reason"] == closure["reason"].strip()
    replay = await client.post(f"{path}/receive", headers=receiver, json=receipt)
    assert replay.json() == partial.json()
    fresh = {**receipt, "idempotency_key": "another-delivery"}
    assert (await client.post(f"{path}/receive", headers=receiver, json=fresh)).status_code == 409

    assert (await client.get("/purchase-orders?open_only=true", headers=buyer)).json()["total"] == 0
    assert (await client.get("/dashboard/summary", headers=buyer)).json()[
        "open_purchase_orders"
    ] == 0
    history = await client.get(
        f"/audit-logs?resource_type=purchase_order&resource_id={order_id}",
        headers=buyer,
    )
    events = {event["action"]: event for event in history.json()["items"]}
    assert events["PO_DRAFT_EDITED"]["changes"]["items"]
    assert events["PO_REMAINDER_CLOSED"]["changes"]["closed"][0]["qty"] == 40
    assert (await db_session.scalar(select(InventoryBalance))).qty_on_hand == 60


@pytest.mark.asyncio
async def test_archived_sku_is_blocked_on_new_orders_and_existing_orders_can_be_received(
    client,
    users,
    catalog,
    db_session,
):
    buyer, receiver = (users[role]["headers"] for role in ("procurement", "warehouse"))
    request = draft_order(catalog)
    path = await approve_order(client, buyer, request)
    catalog["product"].is_active = False
    await db_session.commit()
    blocked = await client.post("/purchase-orders", headers=buyer, json=request)
    assert blocked.status_code == 409
    assert "archived" in blocked.json()["detail"]
    receipt = await client.post(
        f"{path}/receive",
        headers=receiver,
        json={"items": [{"product_id": str(catalog["product"].id), "qty_received": 5}]},
    )
    assert receipt.status_code == 200
    assert receipt.json()["items"][0]["sku"] == catalog["product"].sku


@pytest.mark.asyncio
async def test_legacy_receipt_key_cannot_add_stock_again(client, users, catalog, db_session):
    buyer, receiver = (users[role]["headers"] for role in ("procurement", "warehouse"))
    path = await approve_order(client, buyer, draft_order(catalog))
    product = catalog["product"]
    po = (await client.get(path, headers=buyer)).json()
    db_session.add(
        InventoryMovement(
            id=uuid.uuid4(),
            warehouse_id=catalog["wh1"].id,
            product_id=product.id,
            delta_qty=12,
            balance_after=12,
            movement_type=MovementType.PO_RECEIPT,
            reference_type="purchase_order",
            reference_id=po["po_number"],
            idempotency_key=f"legacy:%_:{product.id}",
            created_by=users["warehouse"]["user"].id,
        )
    )
    await db_session.commit()
    response = await client.post(
        f"{path}/receive",
        headers=receiver,
        json={
            "items": [{"product_id": str(product.id), "qty_received": 12}],
            "idempotency_key": "legacy:%_",
        },
    )
    assert response.status_code == 409
    assert "before the upgrade" in response.json()["detail"]
    assert len((await db_session.scalars(select(InventoryMovement))).all()) == 1
