import pytest
from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.seed import DEMO_PASSWORD, seed_database


@pytest.fixture
def company_mode(monkeypatch):
    monkeypatch.setattr(get_settings(), "ENVIRONMENT", "company")


@pytest.mark.parametrize("mode", ["company", "public-demo"])
def test_hosted_modes_require_explicit_distinct_secrets(monkeypatch, mode):
    for key in ("SECRET_KEY", "DATABASE_URL", "REDIS_URL", "CORS_ORIGINS"):
        monkeypatch.delenv(key, raising=False)
    config = {"ENVIRONMENT": mode, "CORS_ORIGINS": []}
    with pytest.raises(ValidationError, match="64 hex characters"):
        Settings(_env_file=None, **config)

    config.update(
        SECRET_KEY="a1" * 32,
        DATABASE_URL="postgresql+asyncpg://orchest_app:" + "b2" * 32 + "@postgres/orchest",
        REDIS_URL="redis://:" + "c3" * 32 + "@redis/0",
    )
    assert Settings(_env_file=None, **config).is_hosted
    with pytest.raises(ValidationError, match="distinct"):
        Settings(_env_file=None, **(config | {"SECRET_KEY": "b2" * 32}))
    with pytest.raises(ValidationError, match="explicit origins"):
        Settings(_env_file=None, **(config | {"CORS_ORIGINS": ["*"]}))


@pytest.mark.asyncio
async def test_public_demo_keeps_sign_in_and_protects_accounts(client, db_session, monkeypatch):
    monkeypatch.setattr(get_settings(), "ENVIRONMENT", "public-demo")
    await seed_database(db_session)
    admin_login = await client.post(
        "/auth/login", json={"email": "admin@supplychainos.dev", "password": DEMO_PASSWORD}
    )
    assert admin_login.status_code == 200
    headers = {"Authorization": "Bearer " + admin_login.json()["access_token"]}
    admin = (await client.get("/auth/me", headers=headers)).json()
    new_account = {
        "email": "demo-visitor@example.com",
        "password": "ExamplePasswordOnly!",
        "full_name": "Demo Visitor",
    }
    assert (await client.post("/auth/register", json=new_account)).status_code == 404
    assert (await client.get("/auth/users", headers=headers)).status_code == 404
    assert (await client.post("/auth/users", json=new_account, headers=headers)).status_code == 404
    assert (
        await client.patch(
            f"/auth/users/{admin['id']}",
            headers=headers,
            json={"role": "viewer", "is_active": False},
        )
    ).status_code == 404
    assert (await client.get("/auth/me", headers=headers)).json()["role"] == "admin"
    for role in ("procurement", "warehouse"):
        login = await client.post(
            "/auth/login", json={"email": f"{role}@supplychainos.dev", "password": DEMO_PASSWORD}
        )
        assert login.status_code == 200


@pytest.mark.asyncio
async def test_public_demo_refuses_a_database_with_staff(db_session, users, monkeypatch):
    monkeypatch.setattr(get_settings(), "ENVIRONMENT", "public-demo")
    with pytest.raises(RuntimeError, match="reserved for the demo"):
        await seed_database(db_session)


@pytest.mark.asyncio
async def test_company_accounts_require_admin_provisioning_and_respect_disabling(
    client,
    users,
    company_mode,
):
    admin = users["admin"]["headers"]
    warehouse = users["warehouse"]["headers"]
    account = {
        "email": "new-warehouse@example.com",
        "password": "StrongLogin9246!9823",
        "full_name": "New Warehouse",
        "role": "warehouse",
    }
    assert (await client.post("/auth/register", json=account)).status_code == 404
    assert (await client.post("/auth/users", json=account)).status_code == 401
    assert (await client.post("/auth/users", headers=warehouse, json=account)).status_code == 403
    demo = await client.post(
        "/auth/users", headers=admin, json=account | {"email": "admin@supplychainos.dev"}
    )
    assert demo.status_code == 422
    created = await client.post("/auth/users", json=account, headers=admin)
    assert created.status_code == 201, created.text
    assert created.json()["role"] == "warehouse"
    assert "password" not in created.json()
    assert (await client.post("/auth/users", json=account, headers=admin)).status_code == 409

    login = await client.post("/auth/login", json={k: account[k] for k in ("email", "password")})
    assert login.status_code == 200
    tokens = login.json()
    new_user = {"Authorization": "Bearer " + tokens["access_token"]}
    my_id = users["admin"]["user"].id
    assert (
        await client.patch(f"/auth/users/{my_id}", headers=admin, json={"role": "viewer"})
    ).status_code == 409
    account_id = created.json()["id"]
    disabled = await client.patch(
        f"/auth/users/{account_id}", headers=admin, json={"role": "warehouse", "is_active": False}
    )
    assert disabled.status_code == 200
    assert (await client.get("/auth/me", headers=new_user)).status_code == 401
    assert (
        await client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    ).status_code == 401


@pytest.mark.asyncio
async def test_company_financials_exports_and_stock_audit_are_role_scoped(
    client,
    users,
    catalog,
    company_mode,
):
    admin = users["admin"]["headers"]
    buyer = users["procurement"]["headers"]
    receiver = users["warehouse"]["headers"]
    viewer = users["viewer"]["headers"]
    product_id = str(catalog["product"].id)
    wh_id = str(catalog["wh1"].id)
    order = await client.post(
        "/purchase-orders",
        headers=buyer,
        json={
            "supplier_id": str(catalog["supplier"].id),
            "warehouse_id": wh_id,
            "items": [{"product_id": product_id, "ordered_qty": 12, "unit_cost": "34.56"}],
        },
    )
    po_path = f"/purchase-orders/{order.json()['id']}"
    for action in ("submit", "approve"):
        assert (await client.post(f"{po_path}/{action}", headers=buyer)).status_code == 200
    receipt = {
        "items": [{"product_id": product_id, "qty_received": 12}],
        "idempotency_key": "company-receipt",
    }
    for _ in range(2):
        posted = await client.post(f"{po_path}/receive", headers=receiver, json=receipt)
        assert posted.status_code == 200
        assert posted.json()["total_amount"] is None
        assert posted.json()["items"][0]["unit_cost"] is None

    sales_payload = {
        "warehouse_id": wh_id,
        "customer_name": "Restore Test Buyer",
        "items": [{"product_id": product_id, "qty": 2, "unit_price": "60.00"}],
    }
    assert (
        await client.post("/sales-orders", headers=receiver, json=sales_payload)
    ).status_code == 403
    sale = await client.post("/sales-orders", headers=buyer, json=sales_payload)
    assert sale.status_code == 201
    so_path = f"/sales-orders/{sale.json()['id']}"
    assert (await client.put(so_path, headers=receiver, json=sales_payload)).status_code == 403
    assert (await client.get(f"{so_path}/availability", headers=receiver)).json() == {
        product_id: 12
    }
    assert (await client.post(f"{so_path}/confirm", headers=receiver)).json()[
        "total_amount"
    ] is None
    assert (await client.post(f"{so_path}/ship", headers=receiver)).json()["total_amount"] is None
    assert (
        await client.patch(f"/products/{product_id}", headers=receiver, json={"unit_cost": 0})
    ).status_code == 403

    for headers, can_read_cost in (
        (admin, True),
        (buyer, True),
        (receiver, False),
        (viewer, False),
    ):
        for path in (
            "/products?sort=unit_cost",
            "/purchase-orders?sort=total_amount",
            "/sales-orders?sort=total_amount",
            "/inventory/balances?sort=value",
        ):
            assert (await client.get(path, headers=headers)).status_code == (
                200 if can_read_cost else 403
            )
        for path, field in (
            (f"/products/{product_id}", "unit_cost"),
            ("/products", "unit_cost"),
            ("/dashboard/summary", "total_inventory_value"),
            ("/inventory/balances", "unit_cost"),
            (po_path, "total_amount"),
            ("/purchase-orders", "total_amount"),
            (so_path, "total_amount"),
            ("/sales-orders", "total_amount"),
        ):
            response = await client.get(path, headers=headers)
            assert response.status_code == 200, response.text
            payload = response.json()
            if field not in payload:
                payload = payload["items"][0]
            assert (payload[field] is not None) == can_read_cost, (path, payload)
            if path in (po_path, so_path):
                line = payload["items"][0]
                assert (line["line_total"] is not None) == can_read_cost
                assert (
                    line["unit_cost" if path == po_path else "unit_price"] is not None
                ) == can_read_cost
        for path in (po_path + "/pdf", po_path + "/pdf-jobs", "/inventory/export.csv"):
            assert (await client.get(path, headers=headers)).status_code == (
                200 if can_read_cost else 403
            )

    for headers in (receiver, viewer):
        response = await client.post(
            po_path + "/pdf-jobs", headers=headers, json={"request_key": "company-role-restriction"}
        )
        assert response.status_code == 403

    for headers in (buyer, receiver, viewer):
        assert (await client.get("/audit-logs", headers=headers)).status_code == 403
        assert (
            await client.get("/audit-logs?action=PO_ITEMS_RECEIVED", headers=headers)
        ).status_code == 403
    assert (await client.get("/audit-logs", headers=admin)).status_code == 200
    get_history = "/audit-logs?resource_type=purchase_order&action=PO_ITEMS_RECEIVED&resource_id="
    get_history += order.json()["id"]
    assert (await client.get(get_history, headers=viewer)).status_code == 403
    assert (await client.get(get_history, headers=buyer)).json()["total"] == 1
    history = (await client.get(get_history, headers=receiver)).json()
    assert history["total"] == 1
    operation = history["items"][0]["operation_id"]
    scope = f"/audit-logs?operation_id={operation}"
    assert (await client.get(scope, headers=viewer)).status_code == 403
    assert (await client.get(scope, headers=receiver)).json()["total"] == 1
