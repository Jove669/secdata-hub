"""Pytest 公共夹具。

原则（docs/TEST_PLAN.md §2）：
- 默认只跑 `unit`，不连真实依赖；
- 需要 PG/Redis 的用例标 `integration`，并用环境变量显式开启；
- 每个用例结束重置配置缓存，避免用例间污染。
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.core import config
from app.core.config import Settings, get_settings
from tests.probe_target import load_probe_settings


def pytest_configure(config: pytest.Config) -> None:
    # 测试模块收集时就可能导入 app.main，等普通 fixture 开始再隔离已太晚。
    patch = pytest.MonkeyPatch()
    patch.setitem(Settings.model_config, "env_file", None)
    config.add_cleanup(patch.undo)
    config.add_cleanup(get_settings.cache_clear)


@pytest.fixture(autouse=True)
def _reset_settings_cache() -> Iterator[None]:
    """每个用例前后清空 Settings 单例，防止 .env 或 monkeypatch 泄漏。"""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def integration_enabled() -> bool:
    return os.getenv("SECDATA_INTEGRATION", "").lower() in {"1", "true", "yes"}


requires_integration = pytest.mark.skipif(
    not integration_enabled(),
    reason="未开启真实依赖测试，隔离目标与命令见 TEST_PLAN §8.1",
)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--pg-bin", action="append", help="一次性实例专用 PostgreSQL 16 bin 目录")
    parser.addoption("--probe-registry", action="append", help="隔离探活目标登记文件")
    parser.addoption("--probe-run", action="append", help="本次探活运行清单")


@pytest.fixture(scope="session")
def pg_bin(pytestconfig: pytest.Config) -> Path:
    if not integration_enabled():
        pytest.skip("未开启集成测试")
    paths = pytestconfig.getoption("--pg-bin") or []
    if len(paths) != 1 or not any(
        arg.split("=", 1)[0] == "--pg-bin" for arg in pytestconfig.invocation_params.args
    ):
        pytest.fail("临时 PostgreSQL 实例需要显式指定一次 --pg-bin", pytrace=False)
    return Path(paths[0]).resolve(strict=True)


@pytest.fixture
def probe_settings(pytestconfig: pytest.Config, monkeypatch: pytest.MonkeyPatch) -> Settings:
    """在任一探活初始化前同时核对 PG 和 Redis。"""
    if not integration_enabled():
        pytest.skip("未开启集成测试")
    paths = []
    for option in ("--probe-registry", "--probe-run"):
        values = pytestconfig.getoption(option) or []
        args = pytestconfig.invocation_params.args
        if len(values) != 1 or not any(arg.split("=", 1)[0] == option for arg in args):
            pytest.fail(f"请在命令行显式提供一次 {option} 文件路径", pytrace=False)
        paths.append(Path(values[0]))
    try:
        settings = load_probe_settings(*paths)
    except ValueError as exc:
        error = str(exc)
    else:
        # create_app() 也会通过已导入的 get_settings() 取配置，不能再读普通 .env。
        get_settings.cache_clear()
        monkeypatch.setattr(config, "Settings", lambda: settings)
        return settings
    pytest.fail(error, pytrace=False)


@pytest_asyncio.fixture
async def client() -> AsyncIterator[AsyncClient]:
    """ASGI 内联客户端：不起真实端口，不触发 lifespan（依赖按需单独初始化）。"""
    from app.main import create_app

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac
