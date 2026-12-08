"""运维探针测试（P0 验收项之一）。

- `/healthz` 不查依赖，必须永远 200（liveness 不能因依赖故障而重启容器）。
- `/readyz` 在依赖不可用时必须 503，且返回依赖明细（readiness 必须能拦住流量）。
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient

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


async def test_readyz_is_503_when_dependencies_uninitialized(client: AsyncClient) -> None:
    """未初始化引擎/Redis 时，readyz 必须 503 并给出逐项明细，而不是 200 或 500。"""
    resp = await client.get("/readyz")

    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "not_ready"
    assert body["dependencies"]["postgres"]["ok"] is False
    assert body["dependencies"]["redis"]["ok"] is False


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
