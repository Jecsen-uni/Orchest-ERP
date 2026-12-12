import csv
import io
from decimal import Decimal

import pytest
from pypdf import PdfReader

from app.models.inventory import InventoryBalance
from app.models.product import Product


@pytest.mark.asyncio
async def test_purchase_order_pdf_embeds_unicode_and_repeats_headers(
    client, db_session, users, catalog
):
    supplier = catalog["supplier"]
    supplier.name = "株式会社 東京光通信"
    supplier.contact_name = "山田 太郎"
    warehouse = catalog["wh1"]
    warehouse.name = "東京物流センター"
    warehouse.location = "東京都港区"
    products = [
        Product(
            sku=f"SKU-JP-{index:02}-LONG-IDENTIFIER-2026",
            name=(
                f"高精度ネットワーク交換機 Rack switch with a long description reference {index:02}"
            ),
            category="Networking",
            unit_cost=Decimal("1234.56"),
        )
        for index in range(26)
    ]
    db_session.add_all(products)
    await db_session.commit()
    buyer = users["procurement"]["headers"]
    created = await client.post(
        "/purchase-orders",
        headers=buyer,
        json={
            "supplier_id": str(supplier.id),
            "warehouse_id": str(warehouse.id),
            "notes": "納品時は担当者にご連絡ください。\n受領検査は翌営業日に実施します。 Café 🚀",
            "items": [
                {"product_id": str(product.id), "ordered_qty": 2, "unit_cost": "1234.56"}
                for product in products
            ],
        },
    )
    assert created.status_code == 201
    order = created.json()
    response = await client.get(f"/purchase-orders/{order['id']}/pdf", headers=buyer)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    pdf = PdfReader(io.BytesIO(response.content))
    assert len(pdf.pages) > 1
    pages = [page.extract_text() for page in pdf.pages]
    assert "Orchest ERP - Purchase Order" in pages[0]
    for number, page in enumerate(pages, start=1):
        assert "SKU" in page and "Unit cost (USD)" in page and "Subtotal (USD)" in page
        assert order["po_number"] in page
        assert f"Page {number} of {len(pages)}" in page
    text = " ".join(" ".join(pages).split())
    for expected in (
        "株式会社 東京光通信",
        "山田 太郎",
        "東京物流センター",
        "東京都港区",
        "高精度ネットワーク交換機",
        "long description reference 25",
        "納品時は担当者にご連絡ください。",
        "受領検査は翌営業日に実施します。",
        "Café [U+1F680]",
        "Total order amount (USD) 64,197.12",
    ):
        assert expected in text
    assert all(product.sku in "".join(text.split()) for product in products)


@pytest.mark.asyncio
async def test_inventory_csv_exports_all_filtered_rows_in_the_table_sort(
    client, db_session, users, catalog
):
    east, west = catalog["wh1"], catalog["wh2"]
    basic, deluxe, healthy, other = [
        Product(
            sku=sku, name=name, category="Networking", unit_cost=Decimal(cost), reorder_point=10
        )
        for sku, name, cost in (
            ("SKU-EXPORT-1", "Network switch", "125.30"),
            ("SKU-EXPORT-2", "東京 switch", "450.50"),
            ("SKU-EXPORT-3", "Healthy switch", "200.00"),
            ("SKU-EXPORT-4", "Cable", "5.00"),
        )
    ]
    db_session.add_all([basic, deluxe, healthy, other])
    await db_session.flush()
    db_session.add_all(
        [
            InventoryBalance(
                warehouse_id=warehouse.id,
                product_id=product.id,
                qty_on_hand=qty,
                qty_reserved=reserved,
            )
            for warehouse, product, qty, reserved in (
                (east, basic, 4, 0),
                (east, deluxe, 12, 8),
                (east, healthy, 17, 0),
                (east, other, 2, 0),
                (west, basic, 3, 0),
            )
        ]
    )
    await db_session.commit()
    buyer = users["procurement"]["headers"]
    filters = {
        "warehouse_id": str(east.id),
        "search": "switch",
        "low_stock_only": True,
        "sort": "value",
        "direction": "desc",
    }
    listed = await client.get(
        "/inventory/balances", params={**filters, "page_size": 1}, headers=buyer
    )
    assert listed.status_code == 200 and listed.json()["total"] == 2
    exported = await client.get("/inventory/export.csv", params=filters, headers=buyer)
    assert exported.status_code == 200
    rows = list(csv.DictReader(io.StringIO(exported.content.decode("utf-8-sig"))))
    assert [row["SKU"] for row in rows] == [deluxe.sku, basic.sku]
    assert listed.json()["items"][0]["sku"] == rows[0]["SKU"]
    assert rows[0]["Product Name"] == "東京 switch"
    assert rows[0]["Qty Available"] == "4"
    assert rows[0]["Unit Cost (USD)"] == "450.50"
    assert rows[0]["Inventory at Current Item Cost (USD)"] == "5406.00"
    assert all(
        row["Warehouse Code"] == east.code and row["Stock Status"] == "LOW STOCK" for row in rows
    )
