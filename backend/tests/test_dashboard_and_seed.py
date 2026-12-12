from decimal import Decimal

import pytest

from app.models.product import Product
from app.models.warehouse_sku import WarehouseSkuAssignment
from app.seed import seed_database


@pytest.mark.asyncio
async def test_seed_is_idempotent_and_dashboard_renders(client, db_session):
    await seed_database(db_session)
    # Calling seed a second time should be a safe no-op
    await seed_database(db_session)

    login = await client.post(
        "/auth/login",
        json={"email": "admin@supplychainos.dev", "password": "DemoUser123!"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    summary = await client.get("/dashboard/summary", headers=headers)
    assert summary.status_code == 200
    data = summary.json()
    assert data["total_skus"] == 6
    assert data["active_warehouses"] == 3
    assert data["low_stock_count"] >= 1
    assert len(data["movement_trend"]) == 14

    audit = await client.get("/audit-logs", headers=headers)
    assert audit.status_code == 200
    assert audit.json()["total"] >= 1

    report = await client.get("/inventory/reconciliation", headers=headers)
    assert report.status_code == 200, report.text
    assert report.json()["items"] == []
    assert report.json()["total"] == 0


@pytest.mark.asyncio
async def test_assigned_zero_stock_only_counts_receivable_quantities(client, users, catalog):
    buyer = users["procurement"]["headers"]
    operator = users["warehouse"]["headers"]
    viewer = users["viewer"]["headers"]
    admin = users["admin"]["headers"]
    wh_id, other_id = (str(catalog[key].id) for key in ("wh1", "wh2"))
    product_id = str(catalog["product"].id)
    sku_path = f"/warehouses/{wh_id}/skus/{product_id}"

    async def alerts():
        response = await client.get("/dashboard/summary", headers=viewer)
        assert response.status_code == 200
        return response.json()["low_stock_items"]

    async def order(warehouse_id, quantity, approve=True):
        response = await client.post(
            "/purchase-orders",
            headers=buyer,
            json={
                "supplier_id": str(catalog["supplier"].id),
                "warehouse_id": warehouse_id,
                "items": [
                    {"product_id": product_id, "ordered_qty": quantity, "unit_cost": "10.00"}
                ],
            },
        )
        assert response.status_code == 201
        path = f"/purchase-orders/{response.json()['id']}"
        assert (await client.post(path + "/submit", headers=buyer)).status_code == 200
        if approve:
            assert (await client.post(path + "/approve", headers=buyer)).status_code == 200
        return path

    inbound = await order(wh_id, 30)
    await order(wh_id, 12)
    await order(wh_id, 40, approve=False)
    await order(other_id, 60)
    assert await alerts() == []

    assert (await client.put(sku_path, headers=viewer)).status_code == 403
    for _ in range(2):
        assert (await client.put(sku_path, headers=operator)).status_code == 204
    listed = await client.get(
        f"/warehouses/{wh_id}/skus", headers=viewer, params={"search": "test-01"}
    )
    assert [item["product_id"] for item in listed.json()["items"]] == [product_id]
    (alert,) = await alerts()
    assert alert["warehouse_id"] == wh_id
    assert alert["qty_available"] == alert["qty_on_hand"] == 0
    assert alert["qty_incoming"] == 42
    balance = await client.get("/inventory/balances", headers=operator)
    assert balance.json()["total"] == 0

    receipt = await client.post(
        inbound + "/receive",
        headers=operator,
        json={
            "items": [{"product_id": product_id, "qty_received": 5}],
        },
    )
    assert receipt.status_code == 200
    (alert,) = await alerts()
    assert alert["qty_available"] == 5 and alert["qty_incoming"] == 37
    closed = await client.post(
        inbound + "/close-remaining",
        headers=buyer,
        json={"reason": "Supplier discontinued the balance"},
    )
    assert closed.status_code == 200
    (alert,) = await alerts()
    assert alert["qty_incoming"] == 12

    assert (
        await client.patch(f"/products/{product_id}", headers=buyer, json={"is_active": False})
    ).status_code == 200
    assert await alerts() == []
    assert (await client.put(sku_path, headers=operator)).status_code == 409
    for _ in range(2):
        assert (await client.delete(sku_path, headers=operator)).status_code == 204
    events = await client.get("/audit-logs", headers=admin, params={"resource_id": wh_id})
    assert sorted(event["action"] for event in events.json()["items"]) == [
        "WAREHOUSE_SKU_ASSIGNED",
        "WAREHOUSE_SKU_UNASSIGNED",
    ]
    assert (await client.get("/inventory/balances", headers=operator)).json()["items"][0][
        "qty_on_hand"
    ] == 5


@pytest.mark.asyncio
async def test_low_stock_queue_has_stable_pages_for_assigned_skus(
    client, db_session, users, catalog
):
    products = [
        Product(
            sku=f"ALERT-{index:02}",
            name="Assigned SKU",
            category="Stock Test",
            unit_cost=Decimal("1"),
        )
        for index in range(12)
    ]
    db_session.add_all(products)
    await db_session.flush()
    db_session.add_all(
        [
            WarehouseSkuAssignment(warehouse_id=catalog["wh1"].id, product_id=product.id)
            for product in products
        ]
    )
    await db_session.commit()
    for page, first, last in ((1, 0, 9), (2, 10, 11), (99, 10, 11)):
        response = await client.get(
            "/dashboard/summary", params={"low_stock_page": page}, headers=users["admin"]["headers"]
        )
        assert response.status_code == 200
        data = response.json()
        assert (data["low_stock_count"], data["low_stock_page"], data["low_stock_pages"]) == (
            12,
            min(page, 2),
            2,
        )
        assert [item["sku"] for item in data["low_stock_items"]] == [
            f"ALERT-{index:02}" for index in range(first, last + 1)
        ]
