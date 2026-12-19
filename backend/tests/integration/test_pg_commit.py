"""模式 B：每例独享数据库，参与者各自控制真实事务。"""

import asyncio
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from tests.conftest import requires_integration
from tests.pg_identity import guard_pool
from tests.pg_sandbox import Sandbox, isolated_postgres

pytestmark = [pytest.mark.integration, requires_integration]


@pytest.fixture
def commit_db(pg_bin: Path) -> Iterator[Sandbox]:
    # 真实提交无法由外层回滚撤销，每个参数组合都要重新分配。
    with isolated_postgres(pg_bin, case="mode_b") as sandbox:
        yield sandbox


@pytest_asyncio.fixture
async def commit_engine(commit_db: Sandbox) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(
        commit_db.url("qa_app"), poolclass=NullPool, connect_args={"command_timeout": 5}
    )
    guard_pool(engine, commit_db.target, "qa_app", purpose="application")
    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.mark.parametrize("commit_first", [True, False], ids=["commit-first", "rollback-first"])
async def test_commit_and_rollback_visibility(commit_engine: AsyncEngine, commit_first: bool):
    """TC-DB-007：两个事务各写一条，第三条连接只读到已经提交的数据。"""
    markers = text("SELECT marker FROM sample ORDER BY marker")
    pid = text("SELECT pg_backend_pid()")
    xid = text("SELECT pg_current_xact_id()::text")

    # 先固定三条物理连接，再让各会话自行开启事务，不使用模式 A 的保存点。
    async with (
        asyncio.timeout(15),
        commit_engine.connect() as a,
        commit_engine.connect() as b,
        commit_engine.connect() as c,
        AsyncSession(bind=a) as keep,
        AsyncSession(bind=b) as discard,
        AsyncSession(bind=c) as observer,
    ):
        await keep.execute(text("INSERT INTO sample VALUES (1)"))
        await discard.execute(text("INSERT INTO sample VALUES (2)"))
        assert (await keep.scalars(markers)).all() == [0, 1]
        assert (await discard.scalars(markers)).all() == [0, 2]
        writers = {await keep.scalar(pid), await discard.scalar(pid)}
        assert len(writers) == 2

        # 每次观察都结束自己的事务，避免复用之前的数据库快照。
        async def observe(expected: list[int]) -> str:
            async with observer.begin():
                assert await observer.scalar(pid) not in writers
                assert (await observer.scalars(markers)).all() == expected
                return await observer.scalar(xid)

        before = await observe([0])
        if commit_first:
            await keep.commit()
            assert not a.in_transaction() and b.in_transaction()
            between = await observe([0, 1])
            await discard.rollback()
        else:
            await discard.rollback()
            assert a.in_transaction() and not b.in_transaction()
            between = await observe([0])
            await keep.commit()

        assert not a.in_transaction() and not b.in_transaction()
        after = await observe([0, 1])
        assert len({before, between, after}) == 3
        assert not c.in_transaction()

    assert a.closed and b.closed and c.closed
