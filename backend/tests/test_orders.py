"""Order creation and ownership."""

import uuid

from .conftest import PASSWORD


async def test_create_and_read_order(client, product, auth_headers):
    headers, user = auth_headers
    created = await client.post(
        "/orders",
        json={"items": [{"product_id": str(product.id), "quantity": 2}]},
        headers=headers,
    )
    assert created.status_code == 200, created.text
    order = created.json()
    assert order["total"] == 98.0
    assert order["status"] == "pending"
    assert order["user_id"] == user["id"]

    listed = (await client.get("/orders", headers=headers)).json()
    assert [o["id"] for o in listed] == [order["id"]]

    detail = await client.get(f"/orders/{order['id']}", headers=headers)
    assert detail.status_code == 200


async def test_order_for_unknown_product_is_rejected(client, auth_headers):
    headers, _ = auth_headers
    response = await client.post(
        "/orders", json={"items": [{"product_id": str(uuid.uuid4())}]}, headers=headers
    )
    assert response.status_code == 404


async def test_orders_are_not_visible_to_other_users(client, product, auth_headers):
    headers, _ = auth_headers
    order = (
        await client.post(
            "/orders", json={"items": [{"product_id": str(product.id)}]}, headers=headers
        )
    ).json()

    await client.post("/auth/register", json={"email": "eve@example.com", "password": PASSWORD})
    login = await client.post(
        "/auth/login", json={"email": "eve@example.com", "password": PASSWORD}
    )
    eve = {"Authorization": f"Bearer {login.json()['access_token']}"}

    assert (await client.get(f"/orders/{order['id']}", headers=eve)).status_code == 404
    assert (await client.get("/orders", headers=eve)).json() == []
    assert (await client.get(f"/orders/{uuid.uuid4()}", headers=headers)).status_code == 404
