"""Middleware that is not mounted in ``app.main`` is exercised directly."""

import pytest
from fastapi import HTTPException
from starlette.requests import Request
from starlette.responses import Response

from app.middleware import rate_limit
from app.middleware.auth import AuthMiddleware
from app.middleware.rate_limit import RateLimitMiddleware, _get_client_ip
from app.middleware.tenant import TenantMiddleware


def _request(path: str = "/api/things", method: str = "GET", headers: dict | None = None):
    raw = [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
    scope = {
        "type": "http",
        "method": method,
        "path": path,
        "headers": raw,
        "query_string": b"",
        "client": ("203.0.113.9", 1234),
    }
    return Request(scope)


async def _ok(_request: Request) -> Response:
    return Response("ok")


async def _noop_app(scope, receive, send):  # pragma: no cover - never invoked
    return None


class TestTenant:
    middleware = TenantMiddleware(_noop_app)

    async def test_public_paths_and_preflight_have_no_tenant(self):
        request = _request("/health")
        await self.middleware.dispatch(request, _ok)
        assert request.state.tenant_id is None
        preflight = _request("/api/things", method="OPTIONS")
        await self.middleware.dispatch(preflight, _ok)
        assert preflight.state.tenant_id is None

    async def test_api_paths_require_a_tenant(self):
        with pytest.raises(HTTPException) as raised:
            await self.middleware.dispatch(_request("/api/things"), _ok)
        assert raised.value.status_code == 400

    async def test_malformed_tenant_is_rejected(self):
        request = _request(headers={"X-Tenant-ID": "acme'; DROP TABLE users;--"})
        with pytest.raises(HTTPException) as raised:
            await self.middleware.dispatch(request, _ok)
        assert raised.value.status_code == 400

    async def test_valid_tenant_is_recorded(self):
        request = _request(headers={"X-Tenant-ID": "acme_01"})
        response = await self.middleware.dispatch(request, _ok)
        assert response.status_code == 200
        assert request.state.tenant_id == "acme_01"


class TestAuthMiddleware:
    middleware = AuthMiddleware(_noop_app)

    async def test_public_path_passes(self):
        assert (await self.middleware.dispatch(_request("/health"), _ok)).status_code == 200

    async def test_missing_bearer_token_is_rejected(self):
        for headers in ({}, {"Authorization": "Basic abc"}):
            with pytest.raises(HTTPException) as raised:
                await self.middleware.dispatch(_request(headers=headers), _ok)
            assert raised.value.status_code == 401

    async def test_bearer_token_is_forwarded(self):
        request = _request(headers={"Authorization": "Bearer abc"})
        assert (await self.middleware.dispatch(request, _ok)).status_code == 200


class FakePipeline:
    def __init__(self, store: dict):
        self.store, self.ops = store, []

    def zremrangebyscore(self, key, low, high):
        self.ops.append(lambda: 0)

    def zcard(self, key):
        self.ops.append(lambda: len(self.store.get(key, {})))

    def zadd(self, key, mapping):
        self.ops.append(lambda: self.store.setdefault(key, {}).update(mapping))

    def expire(self, key, seconds):
        self.ops.append(lambda: True)

    async def execute(self):
        return [op() for op in self.ops]


class FakeRedis:
    def __init__(self):
        self.store: dict = {}

    def pipeline(self):
        return FakePipeline(self.store)


class TestRateLimit:
    middleware = RateLimitMiddleware(_noop_app)

    def test_client_ip_prefers_proxy_headers(self):
        assert _get_client_ip(_request(headers={"X-Real-IP": " 198.51.100.1 "})) == "198.51.100.1"
        forwarded = _request(headers={"X-Forwarded-For": "198.51.100.2, 10.0.0.1"})
        assert _get_client_ip(forwarded) == "198.51.100.2"
        assert _get_client_ip(_request()) == "203.0.113.9"

    async def test_requests_over_the_limit_are_refused(self, monkeypatch):
        fake = FakeRedis()

        async def get_fake():
            return fake

        monkeypatch.setattr(rate_limit, "get_redis", get_fake)
        monkeypatch.setattr(rate_limit, "RATE_LIMIT", 2)
        # A coarse clock can hand two requests the same timestamp; make it tick.
        ticks = iter(range(1_000, 2_000))
        monkeypatch.setattr(rate_limit.time, "time", lambda: float(next(ticks)))

        first = await self.middleware.dispatch(_request(), _ok)
        assert first.headers["X-RateLimit-Limit"] == "2"
        assert first.headers["X-RateLimit-Remaining"] == "1"
        second = await self.middleware.dispatch(_request(), _ok)
        assert second.headers["X-RateLimit-Remaining"] == "0"
        with pytest.raises(HTTPException) as raised:
            await self.middleware.dispatch(_request(), _ok)
        assert raised.value.status_code == 429

    async def test_store_failure_honours_the_configured_policy(self, monkeypatch):
        async def broken():
            raise ConnectionError("redis down")

        monkeypatch.setattr(rate_limit, "get_redis", broken)
        monkeypatch.setattr(rate_limit, "RATE_LIMIT_FAIL_OPEN", True)
        assert (await self.middleware.dispatch(_request(), _ok)).status_code == 200

        monkeypatch.setattr(rate_limit, "RATE_LIMIT_FAIL_OPEN", False)
        with pytest.raises(HTTPException) as raised:
            await self.middleware.dispatch(_request(), _ok)
        assert raised.value.status_code == 503

    async def test_get_redis_reuses_one_client(self, monkeypatch):
        monkeypatch.setattr(rate_limit, "_redis_pool", None)
        first = await rate_limit.get_redis()
        assert await rate_limit.get_redis() is first
        await first.aclose()
