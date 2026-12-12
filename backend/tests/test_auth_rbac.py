import pytest


@pytest.mark.asyncio
async def test_register_login_refresh_and_rbac(client, users, catalog):
    # Register new viewer account
    reg = await client.post(
        "/auth/register",
        json={
            "email": "newbie@test.dev",
            "password": "StrongPassword123!",
            "full_name": "New Hire",
        },
    )
    assert reg.status_code == 201
    assert reg.json()["role"] == "viewer"

    # Login and refresh
    login = await client.post(
        "/auth/login",
        json={"email": "newbie@test.dev", "password": "StrongPassword123!"},
    )
    assert login.status_code == 200
    tokens = login.json()
    refreshed = await client.post(
        "/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert refreshed.status_code == 200
    assert "access_token" in refreshed.json()

    # Viewer cannot create products (403)
    res_viewer_prod = await client.post(
        "/products",
        headers=users["viewer"]["headers"],
        json={
            "sku": "SKU-NOPE-1",
            "name": "Blocked Product",
            "category": "Test",
            "unit_cost": "10.00",
        },
    )
    assert res_viewer_prod.status_code == 403

    # Warehouse cannot create suppliers (403)
    res_wh_sup = await client.post(
        "/suppliers",
        headers=users["warehouse"]["headers"],
        json={
            "name": "Unauthorized Vendor",
            "contact_name": "Bob",
            "contact_email": "bob@vendor.dev",
        },
    )
    assert res_wh_sup.status_code == 403

    # Procurement CAN create suppliers (201)
    res_proc_sup = await client.post(
        "/suppliers",
        headers=users["procurement"]["headers"],
        json={
            "name": "Approved Vendor Co",
            "contact_name": "Jane",
            "contact_email": "jane@vendor.dev",
        },
    )
    assert res_proc_sup.status_code == 201

    # Admin can list users and promote new user role
    users_list = await client.get("/auth/users", headers=users["admin"]["headers"])
    assert users_list.status_code == 200
    assert len(users_list.json()) >= 5

    new_user_id = reg.json()["id"]
    promote = await client.patch(
        f"/auth/users/{new_user_id}",
        headers=users["admin"]["headers"],
        json={"role": "warehouse"},
    )
    assert promote.status_code == 200
    assert promote.json()["role"] == "warehouse"

    # Catalog update records audit log diff
    prod_id = str(catalog["product"].id)
    patch_prod = await client.patch(
        f"/products/{prod_id}",
        headers=users["admin"]["headers"],
        json={"reorder_point": 22},
    )
    assert patch_prod.status_code == 200
    assert patch_prod.json()["reorder_point"] == 22
