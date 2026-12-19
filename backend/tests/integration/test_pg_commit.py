"""模式 B：每例独享数据库，参与者各自控制真实事务。"""

import asyncio
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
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


@pytest.mark.parametrize("release", [True, False], ids=["release", "timeout"])
async def test_lock_wait_and_timeout(commit_engine: AsyncEngine, release: bool):
    """TC-DB-008：同一主键的插入等待，持有方回滚后继续，超时则撤销整笔写入。"""
    pid = text("SELECT pg_backend_pid()")
    markers = text("SELECT marker FROM sample ORDER BY marker")
    insert = text("INSERT INTO sample VALUES (1) RETURNING marker")

    async with (
        asyncio.timeout(15),
        commit_engine.connect() as a,
        commit_engine.connect() as b,
        commit_engine.connect() as c,
        AsyncSession(bind=a) as holder,
        AsyncSession(bind=b) as waiter,
        AsyncSession(bind=c) as observer,
    ):
        holder_pid = await holder.scalar(pid)
        waiter_pid = await waiter.scalar(pid)
        participants = {"holder": holder_pid, "waiter": waiter_pid}
        assert await holder.scalar(insert) == 1
        # 先成功写入另一条，才能证明超时后没有留下半笔数据。
        await waiter.execute(text("INSERT INTO sample VALUES (2)"))
        assert (await waiter.scalars(markers)).all() == [0, 2]
        if release:
            await waiter.execute(text("SET LOCAL lock_timeout = '4s'"))
        else:
            await waiter.execute(text("SET LOCAL lock_timeout = '1s'"))

        async def observe_wait():
            blocked = text("SELECT :holder = ANY(pg_blocking_pids(:waiter))")
            async with asyncio.timeout(3), observer.begin():
                assert len({holder_pid, waiter_pid, await observer.scalar(pid)}) == 3
                # 只按数据库报告的阻塞关系推进，轮询间隔不决定操作顺序。
                for _ in range(100):
                    if await observer.scalar(blocked, participants):
                        break
                    await asyncio.sleep(0.01)
                else:
                    pytest.fail("未观察到指定事务间的锁等待")
                assert (await observer.scalars(markers)).all() == [0]
            if release:
                await holder.rollback()

        # 观察失败时取消等待，确保释放会话前两个任务都已结束。
        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(observe_wait())
            if release:
                assert await waiter.scalar(insert) == 1
            else:
                with pytest.raises(DBAPIError) as timeout:
                    await waiter.scalar(insert)
                assert timeout.value.orig.sqlstate == "55P03"

        if release:
            assert not a.in_transaction()
            await waiter.commit()
        else:
            assert a.in_transaction()
            await waiter.rollback()
            await holder.rollback()

        assert not a.in_transaction() and not b.in_transaction()
        # 写入连接仍然打开，独立复查不能依赖断开连接来清除锁。
        async with observer.begin():
            expected = [0, 1, 2] if release else [0]
            assert (await observer.scalars(markers)).all() == expected
            locks = text("SELECT count(*) FROM pg_locks WHERE pid IN (:holder, :waiter)")
            assert await observer.scalar(locks, participants) == 0

    assert a.closed and b.closed and c.closed
