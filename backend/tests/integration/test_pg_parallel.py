"""TC-DB-009：两个进程各自分配、使用和回收模式 B 临时库。"""

import asyncio
import multiprocessing
import os
from concurrent.futures import ProcessPoolExecutor
from multiprocessing.connection import Connection
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from tests.conftest import requires_integration
from tests.pg_identity import guard_pool
from tests.pg_sandbox import isolated_postgres

pytestmark = [pytest.mark.integration, requires_integration]


def _wait_for(peer: Connection, stage: str) -> None:
    if not peer.poll(30):
        raise TimeoutError(f"另一进程未到达 {stage}")
    if peer.recv() != stage:
        raise AssertionError(f"另一进程未按约定顺序到达 {stage}")


async def _exercise(engine: AsyncEngine, marker: int, peer: Connection, retire_first: bool):
    markers = text("SELECT marker FROM sample ORDER BY marker")

    async def check(expected: list[int]):
        async with engine.connect() as reader:
            actual = (await reader.scalars(markers)).all()
            if actual != expected:
                raise AssertionError(f"隔离检查失败，预期 {expected}，读到 {actual}")

    async def synchronize(stage: str):
        # 管道只传阶段名，两个进程都完成当前步骤后才能继续。
        await asyncio.to_thread(peer.send, stage)
        await asyncio.to_thread(_wait_for, peer, stage)

    await check([0])
    await synchronize("ready")
    # 固定谁先写，且第一笔必须等第二笔插入成功后才可提交。
    if not retire_first:
        await asyncio.to_thread(_wait_for, peer, "first-inserted")
    async with engine.begin() as writer:
        await writer.execute(text("INSERT INTO sample VALUES (1), (:marker)"), {"marker": marker})
        if retire_first:
            await asyncio.to_thread(peer.send, "first-inserted")
        await synchronize("inserted")

    await synchronize("committed")
    await check([0, 1, marker])
    await synchronize("verified")
    if not retire_first:
        await asyncio.to_thread(_wait_for, peer, "released")
        await check([0, 1, marker])
        async with engine.begin() as writer:
            await writer.execute(text("INSERT INTO sample VALUES (99)"))
        await check([0, 1, marker, 99])


def _run(pg_bin: Path, marker: int, peer: Connection, retire_first: bool):
    with peer:
        with isolated_postgres(pg_bin, case="mode_b") as db, asyncio.Runner() as runner:
            engine = create_async_engine(
                db.url("qa_app"),
                poolclass=NullPool,
                connect_args={"timeout": 5, "command_timeout": 5},
            )
            guard_pool(engine, db.target, "qa_app", purpose="application")
            try:
                runner.run(_exercise(engine, marker, peer, retire_first))
            finally:
                runner.run(engine.dispose())

        # 只有归属核验、删库复查、停服和目录回收全部成功才能通知对方。
        if retire_first:
            peer.send("released")
        return os.getpid(), db.target.cluster_name, db.port


@pytest.mark.parametrize(("first", "second"), [(11, 22), (22, 11)], ids=["a-first", "b-first"])
def test_independent_runs(pg_bin: Path, first: int, second: int):
    """两次使用相同的主键和标记，交换写入与回收顺序。"""
    ctx = multiprocessing.get_context("spawn")
    left, right = ctx.Pipe()
    with left, right, ProcessPoolExecutor(max_workers=2, mp_context=ctx) as workers:
        retiring = workers.submit(_run, pg_bin, first, left, True)
        surviving = workers.submit(_run, pg_bin, second, right, False)
        pid_a, cluster_a, port_a = retiring.result(timeout=120)
        pid_b, cluster_b, port_b = surviving.result(timeout=120)
        assert pid_a != pid_b
        assert cluster_a != cluster_b
        assert port_a != port_b
