"""集成测试（需要真实 PostgreSQL + Redis）。

隔离目标登记、运行清单与命令见 docs/TEST_PLAN.md §8.1。

未设置 SECDATA_INTEGRATION 时整体跳过，避免开发机上"看起来通过"。
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.core.db import check_database, dispose_engine, init_engine
from app.core.redis_client import check_redis, dispose_redis, init_redis
from tests.conftest import requires_integration
from tests.pg_identity import guard_pool
from tests.probe_target import ProbeSettings

pytestmark = [pytest.mark.integration, requires_integration]


async def test_database_reachable(probe_settings: ProbeSettings) -> None:
    engine = init_engine(probe_settings)
    try:
        guard_pool(engine, probe_settings.target, probe_settings.target.app_role)
        ok, detail = await check_database()
    finally:
        await dispose_engine()

    assert ok is True, detail


async def test_redis_reachable(probe_settings: ProbeSettings) -> None:
    init_redis(probe_settings)
    try:
        ok, detail = await check_redis()
    finally:
        await dispose_redis()

    assert ok is True, detail


async def test_readyz_is_200_when_dependencies_ready(
    probe_settings: ProbeSettings, client: AsyncClient
) -> None:
    engine = init_engine(probe_settings)
    try:
        guard_pool(engine, probe_settings.target, probe_settings.target.app_role)
        init_redis(probe_settings)
        resp = await client.get("/readyz")
    finally:
        await dispose_redis()
        await dispose_engine()

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "ready"
    assert body["dependencies"]["postgres"]["ok"] is True
    assert body["dependencies"]["redis"]["ok"] is True
