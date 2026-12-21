"""Shared fixtures: a hermetic SQLite database and an in-process HTTP client.

The environment is pinned before ``app`` is imported so the suite never touches
a developer's .env, a real Postgres, or a real Stripe secret.
"""

import os
import tempfile
from pathlib import Path

_DB_DIR = tempfile.mkdtemp(prefix="citadel-backend-tests-")
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{Path(_DB_DIR, 'test.db').as_posix()}"
os.environ["APP_ENV"] = "test"
os.environ["STRIPE_WEBHOOK_SECRET"] = "whsec_" + "unit-test-signing-secret"

import httpx  # noqa: E402
import pytest  # noqa: E402

from app.core.database import Base, async_session, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models.course import Course  # noqa: E402
from app.models.product import Product  # noqa: E402

PASSWORD = "correct-horse-battery-staple"


@pytest.fixture(autouse=True)
async def _fresh_database():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as http:
        yield http


@pytest.fixture
async def db():
    async with async_session() as session:
        yield session


@pytest.fixture
async def auth_headers(client):
    """Register a user and return (headers, user payload)."""
    created = await client.post(
        "/auth/register",
        json={"email": "ada@example.com", "password": PASSWORD, "full_name": "Ada"},
    )
    assert created.status_code == 201, created.text
    login = await client.post(
        "/auth/login", json={"email": "ada@example.com", "password": PASSWORD}
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}, created.json()


@pytest.fixture
async def product(db):
    item = Product(title="Landing Zone Kit", slug="landing-zone-kit", price=49.0, collection="kits")
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return item


@pytest.fixture
async def course(db):
    item = Course(title="Cloud Basics", slug="cloud-basics", modules=[{"id": "m1"}])
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return item
