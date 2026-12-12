import asyncio

import pytest


@pytest.mark.asyncio
async def test_sales_order_reserve_cancel_and_ship(client, users, catalog):
    wh_headers = users["warehouse"]["headers"]
    proc_headers = users["procurement"]["headers"]
    wh1_id = str(catalog["wh1"].id)
    prod_id = str(catalog["product"].id)

    # Seed 25 units in warehouse
    await client.post(
        "/inventory/adjustments",
        headers=wh_headers,
        json={
            "warehouse_id": wh1_id,
            "product_id": prod_id,
            "delta_qty": 25,
            "notes": "Stock for SO test",
        },
    )

    # Create two Sales Orders: SO1 for 15 units, SO2 for 15 units
    so1 = (
        await client.post(
            "/sales-orders",
            headers=proc_headers,
            json={
                "warehouse_id": wh1_id,
                "customer_name": "Alpha Corp",
                "items": [{"product_id": prod_id, "qty": 15, "unit_price": "700.00"}],
            },
        )
    ).json()
    so2 = (
        await client.post(
            "/sales-orders",
            headers=proc_headers,
            json={
                "warehouse_id": wh1_id,
                "customer_name": "Beta Corp",
                "items": [{"product_id": prod_id, "qty": 15, "unit_price": "700.00"}],
            },
        )
    ).json()

    responses = await asyncio.gather(
        client.post(f"/sales-orders/{so1['id']}/confirm", headers=proc_headers),
        client.post(f"/sales-orders/{so2['id']}/confirm", headers=proc_headers),
    )
    assert sorted(response.status_code for response in responses) == [200, 409]
    winner, loser = (so1, so2) if responses[0].status_code == 200 else (so2, so1)
    conflict = next(response for response in responses if response.status_code == 409)
    assert conflict.json()["detail"] == (
        "Insufficient stock for SKU SKU-TEST-01. Requested 15 units, with 10 available."
    )
    availability_path = f"/sales-orders/{loser['id']}/availability"
    assert (await client.get(availability_path, headers=wh_headers)).json() == {prod_id: 10}

    cancel1 = await client.post(f"/sales-orders/{winner['id']}/cancel", headers=proc_headers)
    assert cancel1.status_code == 200
    assert cancel1.json()["status"] == "CANCELLED"

    assert (await client.get(availability_path, headers=wh_headers)).json() == {prod_id: 25}
    c2_retry = await client.post(f"/sales-orders/{loser['id']}/confirm", headers=proc_headers)
    assert c2_retry.status_code == 200

    path = f"/sales-orders/{loser['id']}/ship"
    ship2, replay = await asyncio.gather(
        client.post(path, headers=wh_headers), client.post(path, headers=wh_headers)
    )
    assert ship2.status_code == replay.status_code == 200
    assert ship2.json() == replay.json()
    assert ship2.json()["status"] == "SHIPPED"
    assert (await client.post(path, headers=wh_headers)).json() == ship2.json()
    ledger = await client.get(
        "/inventory/movements", params={"movement_type": "SO_SHIPMENT"}, headers=wh_headers
    )
    assert ledger.json()["total"] == 1
    movement = ledger.json()["items"][0]
    assert movement["delta_qty"] == -15
    assert movement["operation_id"]
    audit = await client.get(
        "/audit-logs", headers=wh_headers, params={"operation_id": movement["operation_id"]}
    )
    assert audit.json()["total"] == 1
    event = audit.json()["items"][0]
    assert event["action"] == "SO_SHIPPED"
    assert event["actor_id"] == movement["created_by"]
    assert event["resource_id"] == loser["id"]

    bal = (await client.get("/inventory/balances", headers=wh_headers)).json()["items"][0]
    assert bal["qty_on_hand"] == 10
    assert bal["qty_reserved"] == 0
    assert bal["qty_available"] == 10


@pytest.mark.asyncio
async def test_edit_sales_draft_preserves_lines_and_validates_catalog(client, users, catalog):
    buyer = users["procurement"]["headers"]
    product_id = str(catalog["product"].id)
    payload = {
        "warehouse_id": str(catalog["wh1"].id),
        "customer_name": "Sales Draft",
        "items": [{"product_id": product_id, "qty": 2, "unit_price": "20.00"}],
    }
    original = (await client.post("/sales-orders", headers=buyer, json=payload)).json()
    path = f"/sales-orders/{original['id']}"
    product = await client.post(
        "/products",
        headers=buyer,
        json={"sku": "SKU-EXTRA", "name": "Second SKU", "category": "Networking", "unit_cost": 8},
    )
    assert product.status_code == 201
    second_id = product.json()["id"]
    payload["warehouse_id"] = str(catalog["wh2"].id)
    payload["customer_name"] = "Edited Customer"
    payload["items"][0].update(qty=3, unit_price="21.25")
    payload["items"].append({"product_id": second_id, "qty": 1, "unit_price": "10.00"})
    updated = await client.put(path, headers=buyer, json=payload)
    assert updated.status_code == 200
    data = updated.json()
    assert data["so_number"] == original["so_number"]
    assert data["warehouse_code"] == "WH-WEST"
    assert data["customer_name"] == "Edited Customer"
    items = {item["product_id"]: item for item in data["items"]}
    assert items[product_id]["id"] == original["items"][0]["id"]
    assert items[second_id]["sku"] == "SKU-EXTRA"
    assert data["total_amount"] == "73.75"
    assert (await client.get(f"{path}/availability", headers=buyer)).json() == {
        product_id: 0,
        second_id: 0,
    }
    assert (await client.put(path, headers=buyer, json=payload)).status_code == 200
    audit = await client.get(
        "/audit-logs",
        headers=buyer,
        params={"action": "SO_DRAFT_EDITED", "resource_id": original["id"]},
    )
    assert audit.json()["total"] == 1

    assert (
        await client.patch(f"/products/{second_id}", headers=buyer, json={"is_active": False})
    ).is_success
    rejected = await client.post(f"{path}/confirm", headers=buyer)
    assert rejected.status_code == 409
    assert rejected.json()["detail"] == "SKU SKU-EXTRA is archived"
    assert (await client.put(path, headers=buyer, json=payload)).status_code == 409
    assert (await client.post(f"{path}/cancel", headers=buyer)).status_code == 200
    assert (await client.put(path, headers=buyer, json=payload)).json()[
        "detail"
    ] == "Only drafts can be edited"
    assert len((await client.get(path, headers=buyer)).json()["items"]) == 2
