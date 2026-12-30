"""TC-AUTH-033：迁移独立库后，仅用三表 SELECT、INSERT 验证初始化。"""

import asyncio
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.models.permission import Permission
from app.models.role import Role
from app.models.role_permission import RolePermission
from app.repositories.role_seed import acquire_seed_lock, insert_catalog
from app.services.role_seed import SeedBusy, SeedConflict, expected_catalog, seed_roles
from scripts import seed
from tests.conftest import requires_integration
from tests.pg_identity import IdentityError, guard_pool
from tests.pg_migration import check_schema
from tests.pg_migration_runner import migrate, registered_password
from tests.pg_sandbox import _managed_postgres, _session
from tests.role_matrix import documented_matrix

pytestmark = [pytest.mark.integration, requires_integration]


async def _prepare(db, secret):
    async with _session(
        db.port, db.target.database, "qa_migrate", {"qa_migrate": secret}, db.target.cluster_name
    ) as conn:
        await check_schema(conn, db.target, "0007")
        await conn.execute("GRANT SELECT, INSERT ON roles, permissions, role_permissions TO qa_app")


@pytest.fixture
def seed_db(pg_bin: Path):
    with _managed_postgres(pg_bin, case="mode_b_seed") as owner:
        migrate(owner, "empty", "upgrade", "0007", case="mode_b_seed")
        secret = registered_password(owner, case="mode_b_seed")
        asyncio.run(_prepare(owner.sandbox, secret))
        assert set(owner.sandbox.passwords) == {"qa_app"}
        yield owner.sandbox
    assert owner.state == "released"
    assert not owner.record.parent.exists()


async def _verify_access(conn):
    async with conn.transaction(readonly=True):
        rows = await conn.fetch("""
            SELECT relname, privilege FROM pg_catalog.pg_class
            CROSS JOIN unnest(ARRAY['SELECT','INSERT','UPDATE','REFERENCES']) AS privilege
            WHERE relnamespace='public'::regnamespace AND relkind='r'
              AND has_any_column_privilege(oid, privilege)
        """)
        deletable = await conn.fetchval("""
            SELECT EXISTS(SELECT FROM pg_catalog.pg_class
                WHERE relnamespace='public'::regnamespace AND relkind='r'
                AND has_table_privilege(oid, 'DELETE'))
        """)
    allowed = {
        (table, privilege)
        for table in ("permissions", "roles", "role_permissions")
        for privilege in ("SELECT", "INSERT")
    }
    if deletable or {tuple(row) for row in rows} != allowed:
        raise IdentityError("seed_permissions")


def _guard(engine, db):
    guard_pool(engine, db.target, "qa_app", purpose="application")

    @event.listens_for(engine.sync_engine, "checkout")
    def check_access(dbapi_connection, connection_record, connection_proxy):
        dbapi_connection.run_async(_verify_access)


@pytest_asyncio.fixture
async def factory(seed_db):
    engine = create_async_engine(
        seed_db.url("qa_app"),
        poolclass=NullPool,
        connect_args={"command_timeout": 5},
        hide_parameters=True,
    )
    _guard(engine, seed_db)
    try:
        yield async_sessionmaker(engine)
    finally:
        await engine.dispose()


async def _snapshot(factory):
    # 新连接直接查三张原表，连主键和描述一起比较，不复用被测查询。
    async with factory.begin() as session:
        roles = set(await session.execute(select(Role.__table__)))
        perms = set(await session.execute(select(Permission.__table__)))
        grants = set(await session.execute(select(RolePermission.__table__)))
        return roles, perms, grants


async def test_seed_and_repeat(factory):
    assert await seed_roles(factory) is True
    roles, perms, grants = before = await _snapshot(factory)
    assert (len(roles), len(perms), len(grants)) == (5, 26, 80)
    expected, cells = await asyncio.to_thread(documented_matrix)
    assert {(r.code, r.name, r.scope, r.is_system) for r in roles} == expected
    assert {p.code for p in perms} == {code for _, code in cells}
    for p in perms:
        assert (p.resource, p.action) == tuple(p.code.replace("read:all", "read_all").split(":"))
        for r in roles:
            assert ((r.id, p.id) in grants) == cells[r.code, p.code]
    assert await seed_roles(factory) is False
    assert await _snapshot(factory) == before


@pytest.mark.parametrize(
    "fault", ["missing", "extra", "unknown", "role", "system", "action", "partial"]
)
async def test_preserve_conflict(factory, fault):
    catalog = expected_catalog()
    if fault == "missing":
        catalog.grants.remove(("operations_engineer", "event:read"))
    elif fault == "extra":
        catalog.grants.add(("operations_engineer", "event:read:all"))
    elif fault == "unknown":
        catalog.permissions.add(("event:future", "event", "future"))
    elif fault == "role":
        catalog.roles.remove(("mssp_admin", "MSSP Admin", "tenant", True))
        catalog.roles.add(("mssp_admin", "MSSP Admin", "platform", True))
    elif fault == "system":
        catalog.roles.remove(("mssp_admin", "MSSP Admin", "tenant", True))
        catalog.roles.add(("mssp_admin", "MSSP Admin", "tenant", False))
    elif fault == "action":
        catalog.permissions.remove(("event:read:all", "event", "read_all"))
        catalog.permissions.add(("event:read:all", "event", "read:all"))
    async with factory.begin() as session:
        if fault == "partial":
            session.add(Role(code="platform_admin", name="Other"))
        else:
            await insert_catalog(session, catalog)
    before = await _snapshot(factory)
    with pytest.raises(SeedConflict):
        await seed_roles(factory)
    assert await _snapshot(factory) == before


async def test_rollback_and_lock(factory):
    async with factory.begin() as holder:
        assert await acquire_seed_lock(holder)
        with pytest.raises(SeedBusy):
            await seed_roles(factory)
    assert not any(await _snapshot(factory))

    # 在第三张表发出 SQL 前中断，前两张表的真实 INSERT 必须一起回滚。
    def interrupt(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO role_permissions"):
            raise RuntimeError("interrupt")

    engine = factory.kw["bind"].sync_engine
    event.listen(engine, "before_cursor_execute", interrupt)
    try:
        with pytest.raises(RuntimeError, match="interrupt"):
            await seed_roles(factory)
    finally:
        event.remove(engine, "before_cursor_execute", interrupt)
    assert not any(await _snapshot(factory))
    assert await seed_roles(factory) is True


def test_cli_commit_and_repeat(seed_db, monkeypatch, capsys):
    # 仅给脚本本次 qa_app 的连接，取连接前挂载与其他模式 B 测试相同的身份复核。
    url = seed_db.url("qa_app")
    for key in ("APP_DB_USER", "APP_DB_PASSWORD", "APP_DB_HOST", "APP_DB_NAME"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))

    def guarded(target, **options):
        if target != url or options["echo"] or not options["hide_parameters"]:
            raise IdentityError("seed_target")
        engine = create_async_engine(target, **options)
        _guard(engine, seed_db)
        return engine

    monkeypatch.setattr(seed, "create_async_engine", guarded)
    assert seed.main(["--roles"]) == 0
    assert capsys.readouterr().out == "预置授权已提交。\n"
    assert seed.main(["--roles"]) == 0
    assert capsys.readouterr().out == "预置授权完全一致，未写入。\n"
