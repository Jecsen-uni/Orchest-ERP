import asyncio
import uuid

import pytest


@pytest.mark.asyncio
async def test_reorder_default_is_configurable_and_existing_orders_keep_their_terms(
    client, catalog, users
):
    buyer = users["procurement"]["headers"]
    admin = users["admin"]["headers"]
    product_id = str(catalog["product"].id)
    supplier_id = str(catalog["supplier"].id)
    path = f"/products/{product_id}/reorder-default"
    payload = {"supplier_id": supplier_id, "quantity": 40, "unit_cost": "12.50"}

    missing = await client.get(path, headers=buyer)
    assert missing.status_code == 200 and missing.json() is None
    for role in ("warehouse", "viewer"):
        headers = users[role]["headers"]
        assert (await client.get(path, headers=headers)).status_code == 403
        assert (await client.put(path, headers=headers, json=payload)).status_code == 403
        assert (await client.delete(path, headers=headers)).status_code == 403

    configured = await client.put(path, headers=buyer, json=payload)
    assert configured.status_code == 200
    assert configured.json() == {
        **payload,
        "product_id": product_id,
        "supplier_name": catalog["supplier"].name,
        "supplier_is_active": True,
        "line_total": "500.00",
    }
    assert (await client.put(path, headers=buyer, json=payload)).json() == configured.json()
    assert (await client.get("/purchase-orders", headers=buyer)).json()["total"] == 0
    assert (
        await client.put(path, headers=buyer, json={**payload, "quantity": 0})
    ).status_code == 422
    assert (
        await client.put(path, headers=buyer, json={**payload, "unit_cost": "12.501"})
    ).status_code == 422
    draft = await client.post(
        "/purchase-orders",
        headers=buyer,
        json={
            "supplier_id": supplier_id,
            "warehouse_id": str(catalog["wh1"].id),
            "items": [{"product_id": product_id, "ordered_qty": 40, "unit_cost": "12.50"}],
        },
    )
    assert draft.status_code == 201
    revised = await client.put(
        path, headers=admin, json={**payload, "quantity": 42, "unit_cost": "0"}
    )
    assert revised.status_code == 200 and revised.json()["line_total"] == "0.00"
    same_draft = await client.get(f"/purchase-orders/{draft.json()['id']}", headers=buyer)
    assert same_draft.json() == draft.json()

    audit = await client.get(
        "/audit-logs",
        headers=admin,
        params={
            "resource_type": "product",
            "resource_id": product_id,
            "action": "PRODUCT_REORDER_DEFAULT_SAVED",
        },
    )
    assert audit.json()["total"] == 2
    assert audit.json()["items"][0]["changes"]["reorder_default"] == {
        "before": payload,
        "after": {**payload, "quantity": 42, "unit_cost": "0.00"},
    }


@pytest.mark.asyncio
async def test_inactive_catalog_entries_cannot_become_reorder_defaults(client, catalog, users):
    buyer = users["procurement"]["headers"]
    supplier = catalog["supplier"]
    product = catalog["product"]
    path = f"/products/{product.id}/reorder-default"
    payload = {"supplier_id": str(supplier.id), "quantity": 3, "unit_cost": "35.60"}

    assert (
        await client.get(f"/products/{uuid.uuid4()}/reorder-default", headers=buyer)
    ).status_code == 404
    assert (
        await client.put(path, headers=buyer, json={**payload, "supplier_id": str(uuid.uuid4())})
    ).status_code == 404
    assert (await client.put(path, headers=buyer, json=payload)).status_code == 200
    assert (
        await client.patch(f"/suppliers/{supplier.id}", headers=buyer, json={"is_active": False})
    ).status_code == 200
    saved = await client.get(path, headers=buyer)
    assert saved.json()["supplier_is_active"] is False
    assert (
        await client.put(path, headers=buyer, json={**payload, "quantity": 4})
    ).status_code == 409
    assert (await client.get(path, headers=buyer)).json()["quantity"] == 3

    assert (
        await client.patch(f"/suppliers/{supplier.id}", headers=buyer, json={"is_active": True})
    ).status_code == 200
    assert (
        await client.patch(f"/products/{product.id}", headers=buyer, json={"is_active": False})
    ).status_code == 200
    assert (await client.put(path, headers=buyer, json=payload)).status_code == 409
    removed = await client.delete(path, headers=buyer)
    assert removed.status_code == 204 and removed.content == b""
    assert (await client.delete(path, headers=buyer)).status_code == 204
    assert (await client.get(path, headers=buyer)).json() is None


@pytest.mark.asyncio
async def test_concurrent_reorder_default_writes_are_serialized_on_postgres(
    client, catalog, users, db_session
):
    if db_session.get_bind().dialect.name != "postgresql":
        pytest.skip("This test exercises PostgreSQL row locks")
    buyer = users["procurement"]["headers"]
    path = f"/products/{catalog['product'].id}/reorder-default"
    base = {"supplier_id": str(catalog["supplier"].id)}
    updates = [
        {**base, "quantity": 5, "unit_cost": "9.50"},
        {**base, "quantity": 8, "unit_cost": "8.00"},
    ]
    writes = await asyncio.gather(
        *(client.put(path, headers=buyer, json=update) for update in updates)
    )
    assert all(result.status_code == 200 for result in writes)
    current = (await client.get(path, headers=buyer)).json()
    assert current in [result.json() for result in writes]

    history = await client.get(
        "/audit-logs?action=PRODUCT_REORDER_DEFAULT_SAVED", headers=users["admin"]["headers"]
    )
    changes = [row["changes"]["reorder_default"] for row in history.json()["items"]]
    assert len(changes) == 2
    assert changes[1]["before"] is None
    assert changes[0]["before"] == changes[1]["after"]
