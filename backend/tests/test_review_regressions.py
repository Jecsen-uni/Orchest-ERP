import csv
import io

import pytest

from app.models.inventory import MAX_STOCK_QUANTITY


@pytest.mark.asyncio
async def test_catalog_updates_reject_null_required_fields_and_unrepresentable_costs(
    client, users, catalog
):
    admin = users["admin"]["headers"]
    product = f"/products/{catalog['product'].id}"
    supplier = f"/suppliers/{catalog['supplier'].id}"
    warehouse = f"/warehouses/{catalog['wh1'].id}"
    for path, field in ((product, "category"), (supplier, "contact_name"), (warehouse, "name")):
        original = (await client.get(path, headers=admin)).json()
        invalid = await client.patch(path, headers=admin, json={"is_active": False, field: None})
        assert invalid.status_code == 422
        unchanged = (await client.get(path, headers=admin)).json()
        assert unchanged[field] == original[field]
        assert unchanged["is_active"] is True
    for field, value in (("unit_cost", "10000000000.00"), ("reorder_qty", MAX_STOCK_QUANTITY + 1)):
        assert (await client.patch(product, headers=admin, json={field: value})).status_code == 422
    assert (
        await client.patch(supplier, headers=admin, json={"phone": "555-0110"})
    ).status_code == 200
    cleared = await client.patch(supplier, headers=admin, json={"phone": None})
    assert cleared.status_code == 200 and cleared.json()["phone"] is None


@pytest.mark.asyncio
async def test_duplicate_supplier_name_rejects_create_and_rename_without_partial_update(
    client, users, catalog
):
    admin = users["admin"]["headers"]
    name = catalog["supplier"].name
    payload = {"name": name, "contact_name": "Review Buyer", "contact_email": "buyer@orchest.dev"}
    duplicate = await client.post("/suppliers", headers=admin, json=payload)
    assert duplicate.status_code == 409

    created = await client.post(
        "/suppliers", headers=admin, json={**payload, "name": "Second Supplier"}
    )
    assert created.status_code == 201
    path = f"/suppliers/{created.json()['id']}"
    rename = await client.patch(path, headers=admin, json={"name": name, "is_active": False})
    assert rename.status_code == 409
    unchanged = (await client.get(path, headers=admin)).json()
    assert unchanged["name"] == "Second Supplier" and unchanged["is_active"] is True


async def create_po(client, buyer, catalog):
    response = await client.post(
        "/purchase-orders",
        headers=buyer,
        json={
            "warehouse_id": str(catalog["wh1"].id),
            "supplier_id": str(catalog["supplier"].id),
            "items": [
                {"product_id": str(catalog["product"].id), "ordered_qty": 2, "unit_cost": "50.00"}
            ],
        },
    )
    assert response.status_code == 201
    return f"/purchase-orders/{response.json()['id']}"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "collection, entity",
    [("products", "product"), ("suppliers", "supplier"), ("warehouses", "wh1")],
)
async def test_inactive_catalog_blocks_submission_and_approval(
    client, users, catalog, collection, entity
):
    admin = users["admin"]["headers"]
    draft, submitted = [await create_po(client, admin, catalog) for _ in range(2)]
    assert (await client.post(submitted + "/submit", headers=admin)).status_code == 200
    path = f"/{collection}/{catalog[entity].id}"
    assert (await client.patch(path, headers=admin, json={"is_active": False})).status_code == 200
    assert (await client.post(draft + "/submit", headers=admin)).status_code == 409
    assert (await client.post(submitted + "/approve", headers=admin)).status_code == 409
    assert (await client.post(submitted + "/return-to-draft", headers=admin)).status_code == 200


@pytest.mark.asyncio
async def test_stock_capacity_rejects_receipts_transfers_and_adjustments_atomically(
    client, users, catalog
):
    admin = users["admin"]["headers"]
    east, west = (str(catalog[key].id) for key in ("wh1", "wh2"))
    product_id = str(catalog["product"].id)

    async def adjust(warehouse_id, quantity):
        return await client.post(
            "/inventory/adjustments",
            headers=admin,
            json={
                "warehouse_id": warehouse_id,
                "product_id": product_id,
                "delta_qty": quantity,
                "notes": "Stock capacity regression",
            },
        )

    assert (await adjust(east, MAX_STOCK_QUANTITY + 1)).status_code == 422
    assert (await adjust(east, MAX_STOCK_QUANTITY)).status_code == 201
    assert (await adjust(west, 1)).status_code == 201
    assert (await adjust(east, 1)).status_code == 409
    transfer = await client.post(
        "/inventory/transfers",
        headers=admin,
        json={
            "from_warehouse_id": west,
            "to_warehouse_id": east,
            "product_id": product_id,
            "qty": 1,
        },
    )
    assert transfer.status_code == 409

    order = await create_po(client, admin, catalog)
    for action in ("submit", "approve"):
        assert (await client.post(order + "/" + action, headers=admin)).status_code == 200
    receipt = {
        "items": [{"product_id": product_id, "qty_received": 1}],
        "idempotency_key": "capacity-receipt",
    }
    assert (await client.post(order + "/receive", headers=admin, json=receipt)).status_code == 409
    assert (await client.get(order, headers=admin)).json()["items"][0]["received_qty"] == 0
    balances = (await client.get("/inventory/balances", headers=admin)).json()["items"]
    assert {row["warehouse_id"]: row["qty_on_hand"] for row in balances} == {
        east: MAX_STOCK_QUANTITY,
        west: 1,
    }
    assert (await client.get("/inventory/movements", headers=admin)).json()["total"] == 2
    assert (await adjust(east, -1)).status_code == 201
    assert (await client.post(order + "/receive", headers=admin, json=receipt)).status_code == 200


@pytest.mark.asyncio
async def test_csv_keeps_catalog_text_literal_and_keeps_amounts_numeric(client, users, catalog):
    admin = users["admin"]["headers"]
    product, warehouse = str(catalog["product"].id), str(catalog["wh1"].id)
    label = '+ Field label,"quoted"'
    assert (
        await client.patch(f"/products/{product}", headers=admin, json={"name": label})
    ).status_code == 200
    assert (
        await client.post(
            "/inventory/adjustments",
            headers=admin,
            json={
                "warehouse_id": warehouse,
                "product_id": product,
                "delta_qty": 2,
                "notes": "Export cell validation",
            },
        )
    ).status_code == 201
    response = await client.get("/inventory/export.csv", headers=admin)
    (row,) = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert row["Product Name"] == "'" + label
    assert row["Qty On Hand"] == "2" and row["Unit Cost (USD)"] == "500.00"
