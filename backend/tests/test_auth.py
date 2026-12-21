"""Registration, login and bearer-token resolution."""

import uuid

import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select

from app.core.security import create_access_token
from app.middleware.auth import get_current_user
from app.models.user import Tenant, User

from .conftest import PASSWORD


async def test_register_creates_owner_and_tenant(client, db):
    response = await client.post(
        "/auth/register",
        json={"email": "grace@example.com", "password": PASSWORD, "tenant_name": "Hopper & Co"},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["role"] == "owner"
    assert "password" not in body and "hashed_password" not in body
    tenant = (await db.execute(select(Tenant))).scalar_one()
    assert tenant.slug == "hopper-co"
    user = (await db.execute(select(User))).scalar_one()
    assert user.hashed_password != PASSWORD


async def test_register_rejects_duplicate_email(client, auth_headers):
    response = await client.post(
        "/auth/register", json={"email": "ada@example.com", "password": PASSWORD}
    )
    assert response.status_code == 400


async def test_register_rejects_malformed_email(client):
    response = await client.post("/auth/register", json={"email": "nope", "password": PASSWORD})
    assert response.status_code == 422


async def test_login_rejects_wrong_password_and_unknown_user(client, auth_headers):
    wrong = await client.post(
        "/auth/login", json={"email": "ada@example.com", "password": "not-the-password"}
    )
    assert wrong.status_code == 401
    unknown = await client.post(
        "/auth/login", json={"email": "nobody@example.com", "password": PASSWORD}
    )
    assert unknown.status_code == 401


async def test_login_rejects_disabled_account(client, auth_headers, db):
    user = (await db.execute(select(User))).scalar_one()
    user.is_active = False
    await db.commit()
    response = await client.post(
        "/auth/login", json={"email": "ada@example.com", "password": PASSWORD}
    )
    assert response.status_code == 403


def _credentials(token: str) -> HTTPAuthorizationCredentials:
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)


async def test_current_user_resolves_from_token(auth_headers, db):
    headers, created = auth_headers
    token = headers["Authorization"].removeprefix("Bearer ")
    user = await get_current_user(_credentials(token), db)
    assert str(user.id) == created["id"]


@pytest.mark.parametrize(
    "token_factory",
    [
        lambda: "not-a-jwt",
        lambda: create_access_token({"tenant": "x"}),
        lambda: create_access_token({"sub": str(uuid.uuid4())}),
    ],
    ids=["garbage", "no-subject", "unknown-user"],
)
async def test_current_user_rejects_bad_tokens(db, token_factory):
    with pytest.raises(HTTPException) as raised:
        await get_current_user(_credentials(token_factory()), db)
    assert raised.value.status_code == 401


async def test_protected_route_requires_bearer_token(client):
    response = await client.get("/orders")
    assert response.status_code in (401, 403)
