"""模式 A：真实 FastAPI 依赖注入、会话提交、外层回滚和新连接复查。"""

from collections.abc import AsyncIterator, Iterator
from contextlib import nullcontext
from pathlib import Path
from typing import Annotated

import pytest
import pytest_asyncio
from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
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
    with isolated_postgres(pg_bin, case="mode_a") as sandbox:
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
    """TC-DB-003：正常返回和请求异常都要回滚。"""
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


async def test_session_commits_preserve_outer_transaction(app_engine: AsyncEngine):
    """TC-DB-004：同一请求连续提交两次，只有外层事务能看到写入。"""
    app = FastAPI()
    markers = text("SELECT marker FROM sample ORDER BY marker")
    pid = text("SELECT pg_backend_pid()")
    xid = text("SELECT pg_current_xact_id()::text")

    async def check_independent_reader():
        # 每次提交之后才建立新连接，避免沿用提交前的快照。
        async with app_engine.connect() as observer:
            assert await observer.scalar(pid) != writer_pid
            assert (await observer.scalars(markers)).all() == [0]

    @app.post("/sample")
    async def write(session: Annotated[AsyncSession, Depends(get_session)]):
        for marker, expected in [(1, [0, 1]), (2, [0, 1, 2])]:
            await session.execute(text("INSERT INTO sample VALUES (:marker)"), {"marker": marker})
            assert await session.scalar(pid) == writer_pid
            assert writer.in_nested_transaction()
            await session.commit()

            # 直接从外层连接读，避免通过 Session 查询时自动开始下一次事务。
            assert not session.in_transaction()
            assert not writer.in_nested_transaction()
            assert writer.get_transaction() is outer and outer.is_active
            assert await writer.scalar(xid) == outer_xid
            assert (await writer.scalars(markers)).all() == expected
            await check_independent_reader()
        return {"written": 2}

    async with rollback_case(app, app_engine) as writer:
        outer = writer.get_transaction()
        assert outer is not None
        writer_pid = await writer.scalar(pid)
        outer_xid = await writer.scalar(xid)
        assert (await writer.scalars(markers)).all() == [0]
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
            response = await http.post("/sample")
            assert response.status_code == 200
            assert response.json() == {"written": 2}
        assert (await writer.scalars(markers)).all() == [0, 1, 2]

    assert writer.closed and not outer.is_active
    assert get_session not in app.dependency_overrides
    await check_independent_reader()


async def test_savepoint_rollback_recovers_after_duplicate_key(app_engine: AsyncEngine):
    """TC-DB-005：主键冲突后只撤销保存点内的写入，同一会话能继续读写。"""
    app = FastAPI()
    markers = text("SELECT marker FROM sample ORDER BY marker")
    pid = text("SELECT pg_backend_pid()")
    xid = text("SELECT pg_current_xact_id()::text")

    @app.post("/sample")
    async def write(session: Annotated[AsyncSession, Depends(get_session)]):
        assert await session.scalar(pid) == writer_pid
        assert writer.in_nested_transaction()
        await session.execute(text("INSERT INTO sample VALUES (2)"))
        assert (await session.scalars(markers)).all() == [0, 1, 2]

        with pytest.raises(IntegrityError) as duplicate:
            await session.execute(text("INSERT INTO sample VALUES (1)"))
        assert duplicate.value.orig.sqlstate == "23505"
        # 捕获 Python 异常后，PostgreSQL 仍会拒绝当前事务段内的查询。
        with pytest.raises(DBAPIError) as aborted:
            await session.scalars(markers)
        assert aborted.value.orig.sqlstate == "25P02"

        await session.rollback()
        assert not session.in_transaction()
        assert not writer.in_nested_transaction()
        assert writer.get_transaction() is outer and outer.is_active
        assert await writer.scalar(xid) == outer_xid
        assert (await writer.scalars(markers)).all() == [0, 1]

        assert await session.scalar(pid) == writer_pid
        assert writer.in_nested_transaction()
        await session.execute(text("INSERT INTO sample VALUES (3)"))
        assert (await session.scalars(markers)).all() == [0, 1, 3]
        await session.commit()
        return {"recovered": True}

    async with rollback_case(app, app_engine) as writer:
        outer = writer.get_transaction()
        assert outer is not None
        writer_pid = await writer.scalar(pid)
        outer_xid = await writer.scalar(xid)
        assert (await writer.scalars(markers)).all() == [0]
        await writer.execute(text("INSERT INTO sample VALUES (1)"))
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
            response = await http.post("/sample")
            assert response.status_code == 200
            assert response.json() == {"recovered": True}
        assert await writer.scalar(xid) == outer_xid
        assert (await writer.scalars(markers)).all() == [0, 1, 3]

    assert writer.closed and not outer.is_active
    assert get_session not in app.dependency_overrides
    async with app_engine.connect() as observer:
        assert await observer.scalar(pid) != writer_pid
        assert (await observer.scalars(markers)).all() == [0]
