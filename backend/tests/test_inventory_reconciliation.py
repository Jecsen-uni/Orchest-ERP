from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from app.models.audit_log import AuditLog
from app.models.inventory import InventoryBalance, InventoryMovement, MovementType
from app.models.purchase_order import PurchaseOrderItem
from app.services.audit import record_audit_log


@pytest.mark.asyncio
async def test_reconciliation_finds_historical_differences_without_changing_records(
    client,
    users,
    catalog,
    db_session,
):
    buyer = users["procurement"]["headers"]
    receiver = users["warehouse"]["headers"]
    actor = users["warehouse"]["user"]
    product = catalog["product"]
    east, west = catalog["wh1"], catalog["wh2"]

    # Re-create a legacy PO tally where a receipt was counted twice on the order.
    draft = await client.post(
        "/purchase-orders",
        headers=buyer,
        json={
            "supplier_id": str(catalog["supplier"].id),
            "warehouse_id": str(east.id),
            "items": [{"product_id": str(product.id), "ordered_qty": 30, "unit_cost": "4.00"}],
        },
    )
    path = f"/purchase-orders/{draft.json()['id']}"
    for action in ("submit", "approve"):
        assert (await client.post(f"{path}/{action}", headers=buyer)).status_code == 200
    receipt = await client.post(
        f"{path}/receive",
        headers=receiver,
        json={"items": [{"product_id": str(product.id), "qty_received": 12}]},
    )
    assert receipt.status_code == 200
    po = receipt.json()

    line = (await db_session.scalars(select(PurchaseOrderItem))).one()
    line.received_qty = 24
    balance = (await db_session.scalars(select(InventoryBalance))).one()
    balance.qty_on_hand = 15
    audit = (
        await db_session.scalars(select(AuditLog).where(AuditLog.action == "PO_ITEMS_RECEIVED"))
    ).one()
    await db_session.delete(audit)
    legacy = InventoryMovement(
        warehouse_id=west.id,
        product_id=product.id,
        delta_qty=2,
        balance_after=2,
        movement_type=MovementType.ADJUSTMENT,
        reference_type="manual_adjustment",
        reference_id=None,
        created_by=actor.id,
    )
    db_session.add(legacy)
    await db_session.flush()
    for _ in range(2):
        record_audit_log(
            db_session,
            actor=actor,
            action="STOCK_ADJUSTED",
            resource_type="inventory",
            resource_id=legacy.id,
        )
    await db_session.commit()

    for role in ("procurement", "viewer"):
        assert (
            await client.get("/inventory/reconciliation", headers=users[role]["headers"])
        ).status_code == 403

    result = await client.get("/inventory/reconciliation", headers=receiver)
    assert result.status_code == 200, result.text
    discrepancies = result.json()
    assert discrepancies["total"] == 5
    assert {
        (row["check"], row["warehouse_code"], row["expected"], row["recorded"])
        for row in discrepancies["items"]
    } == {
        ("on_hand", east.code, 12, 15),
        ("on_hand", west.code, 2, 0),
        ("po_receipt", east.code, 24, 12),
        ("operation_audit", None, 1, 0),
        ("adjustment_audit", west.code, 1, 2),
    }
    assert (
        next(row["reference"] for row in discrepancies["items"] if row["check"] == "po_receipt")
        == po["po_number"]
    )

    first_page = await client.get("/inventory/reconciliation?page_size=2", headers=receiver)
    past_end = await client.get("/inventory/reconciliation?page_size=2&page=10", headers=receiver)
    assert first_page.json()["items"] == discrepancies["items"][:2]
    assert past_end.json() == {"items": [], "page": 10, "page_size": 2, "total": 5, "pages": 3}

    current = (await client.get(path, headers=receiver)).json()
    assert current["items"][0]["received_qty"] == 24
    assert await db_session.scalar(select(func.count()).select_from(InventoryMovement)) == 2


@pytest.mark.asyncio
async def test_postgres_ledger_rejects_rewrites_and_accepts_compensating_adjustments(
    client,
    users,
    catalog,
    db_engine,
):
    if db_engine.dialect.name != "postgresql":
        pytest.skip("The ledger trigger is part of the PostgreSQL migration")
    migration = (
        Path(__file__).resolve().parents[1] / "alembic/versions/0003_append_only_stock_ledger.py"
    )
    spec = spec_from_file_location("append_only_stock_ledger_migration", migration)
    assert spec is not None and spec.loader is not None
    module = module_from_spec(spec)
    spec.loader.exec_module(module)

    def migrate(connection, *, upgrade):
        with Operations.context(MigrationContext.configure(connection)):
            (module.upgrade if upgrade else module.downgrade)()

    async with db_engine.begin() as connection:
        await connection.run_sync(migrate, upgrade=True)

    try:
        headers = users["warehouse"]["headers"]
        payload = {
            "warehouse_id": str(catalog["wh1"].id),
            "product_id": str(catalog["product"].id),
            "delta_qty": 10,
            "notes": "Initial count",
        }
        original = await client.post("/inventory/adjustments", headers=headers, json=payload)
        assert original.status_code == 201
        for statement in (
            "UPDATE inventory_movements SET delta_qty = 1",
            "DELETE FROM inventory_movements",
            "TRUNCATE inventory_movements",
        ):
            async with db_engine.connect() as connection:
                with pytest.raises(DBAPIError, match="Stock movements are append-only"):
                    await connection.execute(text(statement))

        correction = await client.post(
            "/inventory/adjustments",
            headers=headers,
            json={
                **payload,
                "delta_qty": -2,
                "notes": "Correction for " + original.json()["operation_id"],
            },
        )
        assert correction.status_code == 201
        assert correction.json()["balance_after"] == 8
        movements = (await client.get("/inventory/movements", headers=headers)).json()["items"]
        assert {item["delta_qty"] for item in movements} == {10, -2}
    finally:
        async with db_engine.begin() as connection:
            await connection.run_sync(migrate, upgrade=False)
