"""TC-DB-003：真实 FastAPI 依赖注入、外层回滚和新连接复查。"""

from collections.abc import AsyncIterator, Iterator
from contextlib import nullcontext
from pathlib import Path
from typing import Annotated

import pytest
import pytest_asyncio
from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.db import get_session
from tests.conftest import requires_integration
from tests.pg_identity import guard_pool
from tests.pg_sandbox import Sandbox, isolated_postgres
from tests.pg_transaction import rollback_case

pytestmark = [pytest.mark.integration, requires_integration]


@pytest.fixture(scope="module")
def transaction_db(pg_bin: Path) -> Iterator[Sandbox]:
    with isolated_postgres(pg_bin, case="TC-DB-003") as sandbox:
        yield sandbox


@pytest_asyncio.fixture
async def app_engine(transaction_db: Sandbox) -> AsyncIterator[AsyncEngine]:
    # NullPool 让复查一定建立新的物理连接，不能复用写入会话。
    engine = create_async_engine(transaction_db.url("qa_app"), poolclass=NullPool)
    guard_pool(engine, transaction_db.target, "qa_app", purpose="application")
    try:
        yield engine
    finally:
        await engine.dispose()


class RequestFailed(Exception):
    """只在已读回本次写入后触发，避免把环境或断言失败当成预期异常。"""


@pytest.mark.parametrize("fail", [False, True], ids=["normal", "exception"])
async def test_rollback_on_exit(app_engine: AsyncEngine, fail: bool):
    app = FastAPI()
    markers = text("SELECT marker FROM sample ORDER BY marker")
    pid = text("SELECT pg_backend_pid()")

    if fail:
        # 验证异常路径会恢复已有覆盖，不会清空整个依赖表。
        app.dependency_overrides[get_session] = get_session
    original = app.dependency_overrides.copy()

    @app.post("/sample")
    async def write(session: Annotated[AsyncSession, Depends(get_session)]):
        assert await session.scalar(pid) == writer_pid
        assert writer.in_nested_transaction()
        await session.execute(text("INSERT INTO sample VALUES (2)"))
        assert (await session.scalars(markers)).all() == [0, 1, 2]
        if fail:
            raise RequestFailed
        return {"written": True}

    expected = pytest.raises(RequestFailed) if fail else nullcontext()
    with expected:
        async with rollback_case(app, app_engine) as writer:
            driver = (await writer.get_raw_connection()).driver_connection
            writer_pid = await writer.scalar(pid)
            assert (await writer.scalars(markers)).all() == [0]
            # 标记 1 写在请求保存点外，仅关闭请求会话不足以撤销它。
            await writer.execute(text("INSERT INTO sample VALUES (1)"))
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as http:
                response = await http.post("/sample")
                assert response.status_code == 200
                assert response.json() == {"written": True}

    assert app.dependency_overrides == original
    assert writer.closed and driver.is_closed()
    async with app_engine.connect() as observer:
        reader = (await observer.get_raw_connection()).driver_connection
        assert await observer.scalar(pid) != writer_pid
        assert (await observer.scalars(markers)).all() == [0]
    assert observer.closed and reader.is_closed()
