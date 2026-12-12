import asyncio

import pytest


@pytest.mark.asyncio
async def test_concurrent_adjustments_never_produce_negative_stock(client, users, catalog):
    """Fire 5 parallel 30-unit deductions against 100 units of stock.

    At most 3 deductions (90 units) may succeed; stock must never drop below zero.
    """
    wh_headers = users["warehouse"]["headers"]
    wh1_id = str(catalog["wh1"].id)
    prod_id = str(catalog["product"].id)

    seed_res = await client.post(
        "/inventory/adjustments",
        headers=wh_headers,
        json={
            "warehouse_id": wh1_id,
            "product_id": prod_id,
            "delta_qty": 100,
            "notes": "Seed 100 units for concurrency test",
        },
    )
    assert seed_res.status_code == 201

    async def deduct_thirty(idx: int):
        return await client.post(
            "/inventory/adjustments",
            headers=wh_headers,
            json={
                "warehouse_id": wh1_id,
                "product_id": prod_id,
                "delta_qty": -30,
                "notes": f"Concurrent draw #{idx}",
            },
        )

    responses = await asyncio.gather(*(deduct_thirty(i) for i in range(5)))
    successes = [r for r in responses if r.status_code == 201]
    conflicts = [r for r in responses if r.status_code == 409]

    assert len(successes) == 3
    assert len(conflicts) == 2

    bal = (await client.get("/inventory/balances", headers=wh_headers)).json()["items"][0]
    assert bal["qty_on_hand"] == 10
