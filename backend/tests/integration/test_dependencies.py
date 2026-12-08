"""集成测试（需要真实 PostgreSQL + Redis）。

运行方式：

    docker compose -f deploy/docker-compose.yml up -d postgres redis
    SECDATA_INTEGRATION=1 pytest -m integration

未设置 SECDATA_INTEGRATION 时整体跳过，避免开发机上"看起来通过"。
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from app.core.db import check_database, dispose_engine, init_engine
from app.core.redis_client import check_redis, dispose_redis, init_redis
from tests.conftest import requires_integration

pytestmark = [pytest.mark.integration, requires_integration]


async def test_database_reachable() -> None:
    settings = get_settings()
    init_engine(settings)
    try:
        ok, detail = await check_database()
    finally:
        await dispose_engine()

    assert ok is True, detail


async def test_redis_reachable() -> None:
    settings = get_settings()
    init_redis(settings)
    try:
        ok, detail = await check_redis()
    finally:
        await dispose_redis()

    assert ok is True, detail


async def test_readyz_is_200_when_dependencies_ready(client: AsyncClient) -> None:
    settings = get_settings()
    init_engine(settings)
    init_redis(settings)
    try:
        resp = await client.get("/readyz")
    finally:
        await dispose_redis()
        await dispose_engine()

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "ready"
    assert body["dependencies"]["postgres"]["ok"] is True
    assert body["dependencies"]["redis"]["ok"] is True
