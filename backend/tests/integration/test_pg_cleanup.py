"""TC-DB-010：独立环境中的资源管理与故障注入，不向应用进程传递管理身份。"""

import asyncio
import json
import multiprocessing
import os
from collections.abc import Iterator
from pathlib import Path

import asyncpg
import pytest

from tests import pg_sandbox
from tests.conftest import requires_integration
from tests.pg_identity import IdentityError, verify_identity
from tests.pg_sandbox import Sandbox, _Allocation, _managed_postgres, _session, confirm_ownership

pytestmark = [pytest.mark.integration, requires_integration]


async def _check_control(db: Sandbox) -> None:
    assert db.control is not None
    # 002 的对照库在创建后已换所有者，仍须匹配原登记中的库名和 OID。
    control = db.control.model_copy(update={"database_owner": "qa_init"})
    async with _session(
        db.port, control.database, "qa_other", db.passwords, control.cluster_name
    ) as reader:
        await verify_identity(reader, control, "qa_other", "probe")
        assert await reader.fetch("SELECT marker, revision FROM sentinel") == [(7, "baseline")]


@pytest.fixture
def allocation(pg_bin: Path) -> Iterator[_Allocation]:
    with _managed_postgres(pg_bin, case="TC-DB-010") as owner:
        asyncio.run(_check_control(owner.sandbox))
        yield owner
        assert owner.state == "released"
        assert json.loads(owner.record.read_bytes())["state"] == "released"
        asyncio.run(_check_control(owner.sandbox))
    assert not owner.record.parent.exists()


async def _check_pending(owner: _Allocation) -> None:
    entry = json.loads(await asyncio.to_thread(owner.record.read_bytes))
    assert entry == {**owner.created, "state": "pending_review"}
    assert entry["target"] == owner.sandbox.target.model_dump()
    with pytest.raises(IdentityError, match="cleanup_state"):
        await owner.release()
    await _check_control(owner.sandbox)


async def _recover(owner: _Allocation) -> None:
    await _check_pending(owner)
    async with owner.manager() as manager:
        await confirm_ownership(manager, owner.sandbox.target)
    await owner.release(recover=True)
    with pytest.raises(IdentityError, match="cleanup_state"):
        await owner.release(recover=True)


def test_failed_body_releases_directory_and_preserves_error(pg_bin: Path):
    failure = RuntimeError("test body failed")
    with (
        pytest.raises(RuntimeError) as caught,
        _managed_postgres(pg_bin, case="TC-DB-010") as owner,
    ):
        asyncio.run(_check_control(owner.sandbox))
        raise failure
    assert caught.value is failure
    assert owner.state == "released"
    assert not owner.record.parent.exists()


async def test_duplicate_name_does_not_transfer_ownership(allocation: _Allocation):
    """第二次申请没有取得建库凭据，只有原分配能完成回收。"""
    async with allocation.manager() as manager:
        with pytest.raises(IdentityError, match="database_exists"):
            await pg_sandbox._create_target(manager, allocation.maintenance.cluster_name)
        control = allocation.sandbox.control
        assert control is not None
        wrong_oid = allocation.sandbox.target.model_copy(
            update={"database_oid": control.database_oid}
        )
        with pytest.raises(IdentityError, match="cleanup_ownership"):
            await confirm_ownership(manager, wrong_oid)
        await confirm_ownership(manager, allocation.sandbox.target)
    assert json.loads(await asyncio.to_thread(allocation.record.read_bytes)) == allocation.created
    await allocation.release()


async def test_changed_database_name_blocks_cleanup(allocation: _Allocation):
    """实际改名后旧登记失效。仅在确认原 OID 和所有者后撤销本例改名。"""
    target = allocation.sandbox.target
    async with allocation.manager() as manager:
        await confirm_ownership(manager, target)
        await manager.execute("ALTER DATABASE qa_run RENAME TO qa_held")
        try:
            with pytest.raises(IdentityError, match="database_owner"):
                await allocation.release()
            with pytest.raises(IdentityError, match="database_owner"):
                await allocation.release(recover=True)
        finally:
            await confirm_ownership(manager, target.model_copy(update={"database": "qa_held"}))
            await manager.execute("ALTER DATABASE qa_held RENAME TO qa_run")
    await _recover(allocation)


async def test_busy_connection_is_not_forced_off(allocation: _Allocation):
    db = allocation.sandbox
    async with _session(
        db.port, db.target.database, "qa_app", db.passwords, db.target.cluster_name
    ) as app:
        await verify_identity(app, db.target, "qa_app", "application")
        await app.execute("INSERT INTO sample VALUES (1)")
        with pytest.raises(IdentityError, match="cleanup_busy"):
            await allocation.release()
        assert await app.fetchval("SELECT marker FROM sample") == 1
    await _recover(allocation)


async def test_manager_disconnect_before_drop(allocation: _Allocation, monkeypatch):
    async def disconnect_after_check(conn, target):
        await confirm_ownership(conn, target)
        conn.terminate()

    # 只改变断连时机，连接、归属查询和后续回收都访问真实 PostgreSQL。
    with monkeypatch.context() as patch:
        patch.setattr(pg_sandbox, "confirm_ownership", disconnect_after_check)
        with pytest.raises(asyncpg.InterfaceError):
            await allocation.release()
    await _recover(allocation)


async def test_disconnect_after_drop_recovers_without_second_drop(
    allocation: _Allocation, monkeypatch
):
    drop = pg_sandbox._drop_target
    attempts = 0

    async def disconnect_before_confirmation(manager, target):
        nonlocal attempts
        attempts += 1
        await drop(manager, target)
        manager.terminate()

    with monkeypatch.context() as patch:
        patch.setattr(pg_sandbox, "_drop_target", disconnect_before_confirmation)
        with pytest.raises(asyncpg.InterfaceError):
            await allocation.release()
        await _check_pending(allocation)
        async with allocation.manager() as manager:
            assert not await pg_sandbox._target_present(manager, allocation.sandbox.target)
        await allocation.release(recover=True)
        assert attempts == 1


async def test_modified_pending_record_blocks_recovery(allocation: _Allocation):
    await allocation.mark_pending()
    original = await asyncio.to_thread(allocation.record.read_bytes)
    changed = json.loads(original)
    changed["target"]["database_oid"] += 1
    try:
        await asyncio.to_thread(allocation.record.write_bytes, json.dumps(changed).encode())
        with pytest.raises(IdentityError, match="cleanup_record"):
            await allocation.release(recover=True)
    finally:
        await asyncio.to_thread(allocation.record.write_bytes, original)
    await _recover(allocation)


def _interrupted_worker(db: Sandbox) -> None:
    if multiprocessing.parent_process() is None or set(db.passwords) != {"qa_app"}:
        raise RuntimeError("只能在独立应用子进程模拟中断")

    async def run():
        async with _session(
            db.port, db.target.database, "qa_app", db.passwords, db.target.cluster_name
        ) as app:
            await verify_identity(app, db.target, "qa_app", "application")
            await app.execute("INSERT INTO sample VALUES (1)")
            async with app.transaction():
                await app.execute("INSERT INTO sample VALUES (2)")
                # 绕过 finally，让操作系统关闭连接，模拟业务进程突然退出。
                os._exit(23)

    asyncio.run(run())


def _run_worker(worker: multiprocessing.Process, timeout: float) -> int | None:
    worker.start()
    try:
        worker.join(timeout)
        return worker.exitcode
    finally:
        if worker.is_alive():
            worker.terminate()
            worker.join(5)
            if worker.is_alive():
                worker.kill()
                worker.join(5)
        worker.close()


async def _monitor_worker(owner: _Allocation, worker: multiprocessing.Process, join_seconds: float):
    exitcode = None
    try:
        exitcode = await asyncio.to_thread(_run_worker, worker, join_seconds)
        return exitcode
    finally:
        if exitcode != 0:
            await owner.mark_pending()


async def test_worker_timeout_requires_review(allocation: _Allocation):
    ctx = multiprocessing.get_context("spawn")
    blocker = ctx.Event()
    worker = ctx.Process(target=blocker.wait, args=(60,))
    exitcode = await _monitor_worker(allocation, worker, 0)
    assert exitcode is None
    assert worker not in multiprocessing.active_children()
    await _recover(allocation)


async def test_worker_interruption_requires_review(allocation: _Allocation):
    db = allocation.sandbox
    app = Sandbox(db.target, None, db.port, {"qa_app": db.passwords["qa_app"]})
    worker = multiprocessing.get_context("spawn").Process(target=_interrupted_worker, args=(app,))
    exitcode = await _monitor_worker(allocation, worker, 30)
    assert exitcode == 23
    await _recover(allocation)
