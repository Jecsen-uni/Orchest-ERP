import pytest


@pytest.mark.asyncio
async def test_po_state_machine_partial_receipt_and_pdf(client, users, catalog):
    proc_headers = users["procurement"]["headers"]
    wh_headers = users["warehouse"]["headers"]
    prod_id = str(catalog["product"].id)

    # Create draft PO
    create = await client.post(
        "/purchase-orders",
        headers=proc_headers,
        json={
            "supplier_id": str(catalog["supplier"].id),
            "warehouse_id": str(catalog["wh1"].id),
            "items": [{"product_id": prod_id, "ordered_qty": 30, "unit_cost": "480.00"}],
        },
    )
    assert create.status_code == 201
    po_id = create.json()["id"]
    assert create.json()["status"] == "DRAFT"

    # Cannot receive a DRAFT PO
    bad_recv = await client.post(
        f"/purchase-orders/{po_id}/receive",
        headers=wh_headers,
        json={"items": [{"product_id": prod_id, "qty_received": 5}]},
    )
    assert bad_recv.status_code == 409

    # Submit -> Approve (warehouse cannot approve -> 403)
    sub = await client.post(f"/purchase-orders/{po_id}/submit", headers=proc_headers)
    assert sub.status_code == 200
    assert sub.json()["status"] == "SUBMITTED"

    forbidden_app = await client.post(f"/purchase-orders/{po_id}/approve", headers=wh_headers)
    assert forbidden_app.status_code == 403

    app_res = await client.post(f"/purchase-orders/{po_id}/approve", headers=proc_headers)
    assert app_res.status_code == 200
    assert app_res.json()["status"] == "APPROVED"

    # Partial receipt (12 of 30)
    partial = await client.post(
        f"/purchase-orders/{po_id}/receive",
        headers=wh_headers,
        json={"items": [{"product_id": prod_id, "qty_received": 12}]},
    )
    assert partial.status_code == 200
    assert partial.json()["status"] == "PARTIALLY_RECEIVED"

    # Over-receipt rejected (remaining is 18, trying 19)
    over_recv = await client.post(
        f"/purchase-orders/{po_id}/receive",
        headers=wh_headers,
        json={"items": [{"product_id": prod_id, "qty_received": 19}]},
    )
    assert over_recv.status_code == 409

    # Remaining receipt completes PO
    final_recv = await client.post(
        f"/purchase-orders/{po_id}/receive",
        headers=wh_headers,
        json={"items": [{"product_id": prod_id, "qty_received": 18}]},
    )
    assert final_recv.status_code == 200
    assert final_recv.json()["status"] == "RECEIVED"

    # Inventory balance reflects 30 received
    bal = (await client.get("/inventory/balances", headers=wh_headers)).json()["items"][0]
    assert bal["qty_on_hand"] == 30

    # PDF export renders valid PDF bytes
    pdf = await client.get(f"/purchase-orders/{po_id}/pdf", headers=proc_headers)
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF-")
