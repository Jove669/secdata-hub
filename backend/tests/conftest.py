"""Pytest 公共夹具。

原则（docs/TEST_PLAN.md §2）：
- 默认只跑 `unit`，不连真实依赖；
- 需要 PG/Redis 的用例标 `integration`，并用环境变量显式开启；
- 每个用例结束重置配置缓存，避免用例间污染。
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.core.config import get_settings


@pytest.fixture(autouse=True)
def _reset_settings_cache() -> AsyncIterator[None]:
    """每个用例前后清空 Settings 单例，防止 .env 或 monkeypatch 泄漏。"""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def integration_enabled() -> bool:
    return os.getenv("SECDATA_INTEGRATION", "").lower() in {"1", "true", "yes"}


requires_integration = pytest.mark.skipif(
    not integration_enabled(),
    reason="需要真实 PostgreSQL/Redis：设置 SECDATA_INTEGRATION=1 后运行",
)


@pytest_asyncio.fixture
async def client() -> AsyncIterator[AsyncClient]:
    """ASGI 内联客户端：不起真实端口，不触发 lifespan（依赖按需单独初始化）。"""
    from app.main import create_app

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac
