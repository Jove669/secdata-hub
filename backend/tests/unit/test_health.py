"""运维探针测试（P0 验收项之一）。

- `/healthz` 不查依赖，必须永远 200（liveness 不能因依赖故障而重启容器）。
- `/readyz` 在依赖不可用时必须 503，且返回依赖明细（readiness 必须能拦住流量）。
"""

from __future__ import annotations

import asyncio
import logging
from base64 import b64encode
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import quote

import pytest
from httpx import AsyncClient

from app.api import health
from app.core import db, redis_client

pytestmark = pytest.mark.unit


async def test_healthz_returns_ok(client: AsyncClient) -> None:
    resp = await client.get("/healthz")

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["service"] == "backend"
    assert "version" in body


async def test_healthz_does_not_touch_dependencies(client: AsyncClient) -> None:
    """故意不初始化引擎/Redis：healthz 仍须 200。"""
    resp = await client.get("/healthz")

    assert resp.status_code == 200
    assert "dependencies" not in resp.json()


async def test_healthz_skips_both_checks(client: AsyncClient, monkeypatch) -> None:
    postgres = AsyncMock()
    redis = AsyncMock()
    monkeypatch.setattr(health, "check_database", postgres)
    monkeypatch.setattr(health, "check_redis", redis)
    assert (await client.get("/healthz")).status_code == 200
    postgres.assert_not_called()
    redis.assert_not_called()


async def test_readyz_is_503_when_dependencies_uninitialized(client: AsyncClient) -> None:
    """未初始化引擎/Redis 时，readyz 必须 503 并给出逐项明细，而不是 200 或 500。"""
    resp = await client.get("/readyz")

    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "not_ready"
    assert body["dependencies"]["postgres"]["ok"] is False
    assert body["dependencies"]["redis"]["ok"] is False
    assert body["dependencies"] == {
        "postgres": {"ok": False, "detail": "unavailable"},
        "redis": {"ok": False, "detail": "unavailable"},
    }


@pytest.mark.parametrize("pg_ok", [True, False])
@pytest.mark.parametrize("redis_ok", [True, False])
async def test_readyz_driver_results(
    client: AsyncClient, monkeypatch, caplog, pg_ok: bool, redis_ok: bool
) -> None:
    """TC-LOG-006：只在驱动边界注入故障，保留真实检查函数和 HTTP 响应。"""
    pg_marker, redis_marker = "probe-pg/35", "probe-redis/35"
    engine = MagicMock()
    execute = engine.connect.return_value.__aenter__.return_value.execute
    redis = AsyncMock()
    redis.ping.return_value = True
    if not pg_ok:
        execute.side_effect = ConnectionError(f"postgresql://invalid/{pg_marker}")
    if not redis_ok:
        redis.ping.side_effect = TimeoutError(f"redis://invalid/{redis_marker}")
    monkeypatch.setattr(db, "get_engine", lambda: engine)
    monkeypatch.setattr(redis_client, "get_redis", lambda: redis)

    with caplog.at_level(logging.INFO, logger="httpx"):
        resp = await client.get("/readyz", headers={"X-Request-Id": "req-probe-35"})
    execute.assert_awaited_once()
    redis.ping.assert_awaited_once()
    assert resp.headers["X-Request-Id"] == "req-probe-35"
    assert "/readyz" in caplog.text
    for marker in (pg_marker, redis_marker):
        for variant in (
            marker,
            marker.replace("/", "\\/"),
            quote(marker, safe=""),
            b64encode(marker.encode()).decode(),
        ):
            assert variant not in resp.text
            assert variant not in str(resp.headers)
            assert variant not in caplog.text
    assert resp.status_code == (200 if pg_ok and redis_ok else 503)
    body = resp.json()
    assert body["dependencies"]["postgres"]["ok"] is pg_ok
    assert body["dependencies"]["redis"]["ok"] is redis_ok
    assert body == {
        "status": "ready" if pg_ok and redis_ok else "not_ready",
        "dependencies": {
            "postgres": {"ok": pg_ok, "detail": "ok" if pg_ok else "unavailable"},
            "redis": {"ok": redis_ok, "detail": "ok" if redis_ok else "unavailable"},
        },
    }


async def test_redis_negative_ping_is_unavailable(monkeypatch) -> None:
    redis = AsyncMock()
    redis.ping.return_value = False
    monkeypatch.setattr(redis_client, "get_redis", lambda: redis)
    assert await redis_client.check_redis() == (False, "unavailable")


async def test_readyz_ignores_free_text_from_checks(client: AsyncClient, monkeypatch) -> None:
    monkeypatch.setattr(health, "check_database", AsyncMock(return_value=(False, "pg-extra")))
    monkeypatch.setattr(health, "check_redis", AsyncMock(return_value=(True, "redis-extra")))
    resp = await client.get("/readyz")
    assert resp.status_code == 503
    assert resp.json()["dependencies"] == {
        "postgres": {"ok": False, "detail": "unavailable"},
        "redis": {"ok": True, "detail": "ok"},
    }


@pytest.mark.parametrize(
    ("module", "getter", "check"),
    [(db, "get_engine", db.check_database), (redis_client, "get_redis", redis_client.check_redis)],
)
async def test_check_does_not_render_exceptions_or_swallow_cancellation(
    monkeypatch, module, getter, check
) -> None:
    class UnprintableError(Exception):
        def __str__(self):
            raise AssertionError("探针不应格式化异常")

    monkeypatch.setattr(module, getter, MagicMock(side_effect=UnprintableError))
    assert await check() == (False, "unavailable")
    monkeypatch.setattr(module, getter, MagicMock(side_effect=asyncio.CancelledError))
    with pytest.raises(asyncio.CancelledError):
        await check()


async def test_request_id_is_generated_and_echoed(client: AsyncClient) -> None:
    resp = await client.get("/healthz")

    assert resp.headers["X-Request-Id"]


async def test_request_id_is_passed_through(client: AsyncClient) -> None:
    resp = await client.get("/healthz", headers={"X-Request-Id": "req-abc-123"})

    assert resp.headers["X-Request-Id"] == "req-abc-123"


async def test_api_v1_has_no_business_routes_in_p0(client: AsyncClient) -> None:
    """P0 的 /api/v1 必须为空：不得出现假端点或占位数据。"""
    resp = await client.get("/api/v1/tenants")

    assert resp.status_code == 404
