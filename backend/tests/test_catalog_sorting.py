import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.models.product import Product
from app.models.purchase_order import PurchaseOrder, PurchaseOrderItem
from app.models.sales_order import SalesOrder, SalesOrderItem


@pytest.mark.asyncio
async def test_catalog_search_is_literal_and_selected_records_are_addressable(
    client, db_session, catalog, users
):
    product = catalog["product"]
    catalog["wh1"].is_active = False
    catalog["supplier"].is_active = False
    product.sku = "SKU_FINDER"
    db_session.add(Product(sku="SKUXFINDER", name="Other", category="Test", unit_cost=Decimal("1")))
    await db_session.commit()

    headers = users["procurement"]["headers"]
    response = await client.get("/products", params={"search": "sku_finder"}, headers=headers)
    assert [item["id"] for item in response.json()["items"]] == [str(product.id)]

    for path, record in (("warehouses", catalog["wh1"]), ("suppliers", catalog["supplier"])):
        options = await client.get(f"/{path}?active_only=true", headers=headers)
        assert all(row["id"] != str(record.id) for row in options.json()["items"])
        selected = await client.get(f"/{path}/{record.id}", headers=headers)
        assert selected.status_code == 200
        assert selected.json()["name"] == record.name


@pytest.mark.asyncio
async def test_product_sort_is_numeric_and_breaks_ties_across_pages(client, db_session, users):
    headers = users["procurement"]["headers"]
    amounts = ["100.00", "2.00", "2.00", "10.00"]
    records = [
        Product(
            id=uuid.UUID(int=index + 1),
            sku=f"SORT-{index}",
            name="Sort sample",
            category="Test",
            unit_cost=Decimal(amount),
        )
        for index, amount in enumerate(amounts)
    ]
    db_session.add_all(reversed(records))
    await db_session.commit()

    async def matching_ids(direction: str) -> list[str]:
        ids = []
        for page in range(1, 5):
            response = await client.get(
                "/products",
                headers=headers,
                params={
                    "search": "Sort sample",
                    "sort": "unit_cost",
                    "direction": direction,
                    "page": page,
                    "page_size": 1,
                },
            )
            assert response.status_code == 200
            assert response.json()["total"] == 4
            ids.append(response.json()["items"][0]["id"])
        return ids

    ids = [str(record.id) for record in records]
    assert await matching_ids("asc") == [ids[1], ids[2], ids[3], ids[0]]
    assert await matching_ids("desc") == [ids[0], ids[3], ids[1], ids[2]]
    assert (await client.get("/products?sort=unrecognized", headers=headers)).status_code == 422
    assert (
        await client.get("/products?sort=sku&direction=sideways", headers=headers)
    ).status_code == 422


@pytest.mark.asyncio
async def test_order_price_and_date_are_sorted_before_pagination(
    client, db_session, catalog, users
):
    actor = users["procurement"]["user"]
    headers = users["procurement"]["headers"]
    start = datetime(2026, 1, 1, tzinfo=UTC)
    for index, (quantity, price) in enumerate([(2, "12.00"), (2, "1.25"), (5, "3.00")]):
        timestamp = start + timedelta(days=index)
        db_session.add_all(
            [
                PurchaseOrder(
                    po_number=f"PO-SORT-{index}",
                    supplier_id=catalog["supplier"].id,
                    warehouse_id=catalog["wh1"].id,
                    created_by=actor.id,
                    created_at=timestamp,
                    items=[
                        PurchaseOrderItem(
                            product_id=catalog["product"].id,
                            ordered_qty=quantity,
                            unit_cost=Decimal(price),
                        )
                    ],
                ),
                SalesOrder(
                    so_number=f"SO-SORT-{index}",
                    warehouse_id=catalog["wh1"].id,
                    customer_name="Sort customer",
                    created_by=actor.id,
                    created_at=timestamp,
                    items=[
                        SalesOrderItem(
                            product_id=catalog["product"].id,
                            qty=quantity,
                            unit_price=Decimal(price),
                        )
                    ],
                ),
            ]
        )
    await db_session.commit()

    for endpoint, number_field, prefix in (
        ("/purchase-orders", "po_number", "PO"),
        ("/sales-orders", "so_number", "SO"),
    ):
        for field, indices in (("total_amount", [0, 2, 1]), ("created_at", [2, 1, 0])):
            observed = []
            for page in range(1, 4):
                response = await client.get(
                    endpoint,
                    headers=headers,
                    params={"sort": field, "direction": "desc", "page": page, "page_size": 1},
                )
                assert response.status_code == 200, response.text
                observed.append(response.json()["items"][0][number_field])
            assert observed == [f"{prefix}-SORT-{index}" for index in indices]
