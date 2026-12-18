"""TC-DB-002：在一次性 PostgreSQL 16 上验证真实角色和连接池。"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.conftest import integration_enabled, requires_integration
from tests.pg_identity import IdentityError, guard_pool, verify_identity
from tests.pg_sandbox import Sandbox, confirm_ownership, isolated_postgres

pytestmark = [pytest.mark.integration, requires_integration]


@pytest.fixture(scope="module")
def pg(pytestconfig: pytest.Config) -> Iterator[Sandbox]:
    if not integration_enabled():
        pytest.skip("未开启集成测试")
    paths = pytestconfig.getoption("--pg-bin") or []
    if len(paths) != 1 or not any(
        arg.split("=", 1)[0] == "--pg-bin" for arg in pytestconfig.invocation_params.args
    ):
        pytest.fail("TC-DB-002 需要显式指定一次 --pg-bin", pytrace=False)
    with isolated_postgres(Path(paths[0]).resolve(strict=True)) as sandbox:
        yield sandbox


async def test_application_can_use_only_assigned_table(pg: Sandbox):
    engine = create_async_engine(pg.url("qa_app"))
    try:
        async with engine.connect() as conn:
            raw = await conn.get_raw_connection()
            await verify_identity(raw.driver_connection, pg.target, "qa_app", "application")
            await conn.execute(text("INSERT INTO sample VALUES (42)"))
            assert await conn.scalar(text("SELECT marker FROM sample")) == 42
            await conn.rollback()
    finally:
        await engine.dispose()


async def test_probe_rechecks_after_dispose(pg: Sandbox):
    engine = create_async_engine(pg.url("qa_probe"))
    # 首次正常，重建池后把实际路由改到对照库，保持引擎 URL 与登记不变。
    redirected = False

    @event.listens_for(engine.sync_engine, "do_connect")
    def route(dialect, record, args, params):
        if redirected:
            params.update(pg.url("qa_other").translate_connect_args(username="user"))

    guard_pool(engine, pg.target, "qa_probe")
    try:
        async with engine.connect() as conn:
            assert await conn.scalar(text("SELECT current_user")) == "qa_probe"
        await engine.dispose()
        redirected = True
        with pytest.raises(IdentityError, match="database_ok"):
            async with engine.connect() as conn:
                pytest.fail("重建连接池后仍须验证目标")
    finally:
        await engine.dispose()


@pytest.mark.parametrize(
    ("role", "reason"),
    [
        ("qa_direct", "attributes_ok"),
        ("qa_temp", "database_acl_ok"),
        ("qa_schema", "schema_acl_ok"),
        ("qa_cross", "other_databases_ok"),
        ("qa_inherit", "membership_ok"),
        ("qa_switch", "membership_ok"),
        ("qa_default", "defaults_ok"),
        ("qa_app", "objects_ok"),
    ],
)
async def test_excess_privilege_stops_checkout(pg: Sandbox, role: str, reason: str):
    engine = create_async_engine(pg.url(role))
    try:
        guard_pool(engine, pg.target, role)
        with pytest.raises(IdentityError, match=reason):
            async with engine.connect():
                pytest.fail("越权连接不应交给用例")
    finally:
        await engine.dispose()


@pytest.mark.parametrize(
    ("changes", "role", "reason"),
    [
        ({"cluster_name": "another_cluster"}, "qa_probe", "instance_ok"),
        ({"database_oid": 1}, "qa_probe", "database_ok"),
        ({"schema_name": "other_schema"}, "qa_probe", "schema_ok"),
        ({}, "qa_app", "login_ok"),
    ],
)
async def test_registration_mismatch(pg: Sandbox, changes, role, reason):
    engine = create_async_engine(pg.url("qa_probe"))
    try:
        guard_pool(engine, pg.target.model_copy(update=changes), role)
        with pytest.raises(IdentityError, match=reason):
            async with engine.connect():
                pytest.fail("登记不符时不应取得连接")
    finally:
        await engine.dispose()


@pytest.mark.parametrize("scenario", ["alias", "old_pool", "owner_changed"])
async def test_control_database_stays_unchanged(pg: Sandbox, scenario: str):
    # 实际路由到对照库。owner_changed 的登记保留变更前所有者，库名和 OID 正确。
    url = pg.url("qa_other")
    if scenario == "alias":
        url = url.set(database=pg.target.database)
    engine = create_async_engine(
        url, pool_size=1, max_overflow=0, connect_args={"database": pg.control.database}
    )
    observer = create_async_engine(pg.url("qa_other"))
    query = text("SELECT marker, revision FROM sentinel")
    try:
        async with observer.connect() as reader:
            raw = await reader.get_raw_connection()
            # 对照库已换所有者。只调用回收前的只读判定，绝不尝试删除。
            with pytest.raises(IdentityError, match="database_owner"):
                await confirm_ownership(raw.driver_connection, pg.control)
            assert (await reader.execute(query)).all() == [(7, "baseline")]
            if scenario == "old_pool":
                async with engine.connect() as old:
                    assert (
                        await old.scalar(text("SELECT current_database()")) == pg.control.database
                    )
            target = pg.control if scenario == "owner_changed" else pg.target
            guard_pool(engine, target, "qa_other")
            with pytest.raises(IdentityError, match="database_ok"):
                async with engine.connect():
                    pytest.fail("错误目标不能交给调用方")
            assert (await reader.execute(query)).all() == [(7, "baseline")]
    finally:
        await engine.dispose()
        await observer.dispose()
