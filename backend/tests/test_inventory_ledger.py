import asyncio
import uuid

import pytest

from app.models.inventory import InventoryMovement, MovementType


@pytest.mark.asyncio
async def test_adjustment_idempotency_and_transfer_conservation(client, users, catalog):
    wh1_id = str(catalog["wh1"].id)
    wh2_id = str(catalog["wh2"].id)
    prod_id = str(catalog["product"].id)
    wh_headers = users["warehouse"]["headers"]

    adjustment = {
        "warehouse_id": wh1_id,
        "product_id": prod_id,
        "delta_qty": 50,
        "notes": "Initial dock intake",
        "idempotency_key": "idem-adj-001",
    }

    async def adjust(payload):
        return await client.post("/inventory/adjustments", headers=wh_headers, json=payload)

    adj1, adj_replay = await asyncio.gather(adjust(adjustment), adjust(adjustment))
    assert adj1.status_code == adj_replay.status_code == 201
    assert adj_replay.json() == adj1.json()
    assert adj1.json()["balance_after"] == 50
    assert (await adjust({**adjustment, "delta_qty": 51})).status_code == 409
    events = await client.get(
        "/audit-logs",
        params={"action": "STOCK_ADJUSTED"},
        headers=wh_headers,
    )
    assert events.json()["total"] == 1
    event = events.json()["items"][0]
    assert event["resource_id"] == adj1.json()["id"]
    assert event["operation_id"] == adj1.json()["operation_id"]
    assert event["operation_id"] is not None

    # Cannot deduct more than available (409)
    over_deduct = await client.post(
        "/inventory/adjustments",
        headers=wh_headers,
        json={
            "warehouse_id": wh1_id,
            "product_id": prod_id,
            "delta_qty": -51,
            "notes": "Invalid over-deduction",
        },
    )
    assert over_deduct.status_code == 409

    transfer = {
        "from_warehouse_id": wh1_id,
        "to_warehouse_id": wh2_id,
        "product_id": prod_id,
        "qty": 20,
        "notes": "Rebalance west coast",
        "idempotency_key": "t" * 128,
    }

    async def move(payload):
        return await client.post("/inventory/transfers", headers=wh_headers, json=payload)

    trf, retry = await asyncio.gather(move(transfer), move(transfer))
    assert trf.status_code == retry.status_code == 201
    assert trf.json() == retry.json()
    assert (await move({**transfer, "qty": 21})).status_code == 409
    movements = trf.json()
    assert len(movements) == 2
    assert {m["movement_type"] for m in movements} == {"TRANSFER_OUT", "TRANSFER_IN"}
    operation_id = movements[0]["operation_id"]
    assert operation_id and all(m["operation_id"] == operation_id for m in movements)
    related = await client.get(
        "/inventory/movements", params={"operation_id": operation_id}, headers=wh_headers
    )
    assert related.json()["total"] == 2
    events = await client.get(
        "/audit-logs", params={"operation_id": operation_id}, headers=wh_headers
    )
    assert events.json()["total"] == 1
    event = events.json()["items"][0]
    assert event["actor_id"] == movements[0]["created_by"] == movements[1]["created_by"]
    assert event["action"] == "STOCK_TRANSFERRED"

    # Verify conserved total across balances (30 + 20 = 50)
    balances = (await client.get("/inventory/balances", headers=wh_headers)).json()["items"]
    by_wh = {b["warehouse_id"]: b["qty_on_hand"] for b in balances}
    assert by_wh[wh1_id] == 30
    assert by_wh[wh2_id] == 20

    # CSV export works
    csv_res = await client.get("/inventory/export.csv", headers=wh_headers)
    assert csv_res.status_code == 200
    assert "SKU-TEST-01" in csv_res.text


@pytest.mark.asyncio
async def test_transfer_replay_recognizes_movements_from_before_operation_tracking(
    client,
    users,
    catalog,
    db_session,
):
    actor = users["warehouse"]["user"]
    headers = users["warehouse"]["headers"]
    source, destination = catalog["wh1"], catalog["wh2"]
    product = catalog["product"]
    reference = str(uuid.uuid4())
    outgoing = InventoryMovement(
        warehouse_id=source.id,
        product_id=product.id,
        delta_qty=-9,
        balance_after=11,
        movement_type=MovementType.TRANSFER_OUT,
        reference_type="transfer",
        reference_id=reference,
        idempotency_key="legacy:out",
        created_by=actor.id,
        notes=f"Transfer to {destination.code}",
    )
    incoming = InventoryMovement(
        warehouse_id=destination.id,
        product_id=product.id,
        delta_qty=9,
        balance_after=9,
        movement_type=MovementType.TRANSFER_IN,
        reference_type="transfer",
        reference_id=reference,
        idempotency_key="legacy:in",
        created_by=actor.id,
        notes=f"Transfer from {source.code}",
    )
    payload = {
        "from_warehouse_id": str(source.id),
        "to_warehouse_id": str(destination.id),
        "product_id": str(product.id),
        "qty": 9,
        "idempotency_key": "legacy",
    }
    db_session.add(outgoing)
    await db_session.commit()
    partial = await client.post("/inventory/transfers", headers=headers, json=payload)
    assert partial.status_code == 409
    db_session.add(incoming)
    await db_session.commit()

    replay = await client.post("/inventory/transfers", headers=headers, json=payload)
    assert replay.status_code == 201
    assert [item["id"] for item in replay.json()] == [str(outgoing.id), str(incoming.id)]
    conflict = await client.post(
        "/inventory/transfers", headers=headers, json={**payload, "qty": 8}
    )
    assert conflict.status_code == 409
    assert (await client.get("/inventory/movements", headers=headers)).json()["total"] == 2
