"""TC-AUTH-064：在一次性模式 B 库验证管理员首建，不连接部署库。"""

import asyncio
import os
import secrets
import sys
from pathlib import Path

import pytest
import pytest_asyncio
from argon2 import PasswordHasher
from pydantic import SecretStr
from sqlalchemy import event, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.services.bootstrap import BootstrapError, BootstrapResult, bootstrap_admin
from app.services.role_seed import SeedBusy
from scripts import seed
from tests.conftest import requires_integration
from tests.pg_identity import IdentityError, guard_pool
from tests.pg_migration import check_schema
from tests.pg_migration_runner import migrate, registered_password
from tests.pg_sandbox import _managed_postgres, _session
from tests.role_matrix import documented_matrix

pytestmark = [pytest.mark.integration, requires_integration]


def _password():
    return SecretStr(secrets.token_urlsafe(24) + "aZ8!")


_READ_COLUMNS = {
    "users": {
        "id",
        "username",
        "is_platform_admin",
        "must_change_password",
        "status",
        "deleted_at",
        "auth_version",
        "failed_login_count",
        "last_login_at",
    },
    "audit_logs": {"action", "resource_id", "result"},
}


async def _prepare(db, secret, state):
    async with _session(
        db.port, db.target.database, "qa_migrate", {"qa_migrate": secret}, db.target.cluster_name
    ) as conn:
        await check_schema(conn, db.target, "0007")
        roles, cells = await asyncio.to_thread(documented_matrix)
        async with conn.transaction():
            await conn.executemany(
                "INSERT INTO roles(code,name,scope,is_system) VALUES ($1,$2,$3,$4)", sorted(roles)
            )
            permissions = {p for _, p in cells}
            await conn.executemany(
                "INSERT INTO permissions(code,resource,action) VALUES ($1,$2,$3)",
                [(p, *p.replace("read:all", "read_all").split(":")) for p in permissions],
            )
            await conn.executemany(
                "INSERT INTO role_permissions SELECT r.id,p.id FROM roles r, permissions p "
                "WHERE r.code=$1 AND p.code=$2",
                [pair for pair, allowed in cells.items() if allowed and state != "missing"],
            )
            if state in ("deleted", "disabled", "unbound"):
                await conn.execute(
                    "INSERT INTO users(username,password_hash,status,deleted_at,is_platform_admin) "
                    "VALUES ('lin','fixture',$1,CASE WHEN $2 THEN now() END,$3)",
                    "disabled" if state == "disabled" else "active",
                    state == "deleted",
                    state == "unbound",
                )
            if state == "history":
                await conn.execute(
                    "INSERT INTO audit_logs(action,resource_type,resource_id,result) "
                    "VALUES ('user.bootstrap_admin','user',gen_random_uuid(),'success')"
                )
            # 额外只读哈希和审计列供隔离断言，生产首建不需要读这些值。
            await conn.execute("""
                GRANT SELECT ON roles,permissions,role_permissions,user_roles
                    TO qa_app;
                GRANT INSERT(username,password_hash,is_platform_admin,must_change_password)
                    ON users TO qa_app;
                GRANT INSERT(user_id,role_id) ON user_roles TO qa_app;
                GRANT INSERT(action,resource_type,resource_id,result,detail)
                    ON audit_logs TO qa_app;
            """)

            if state == "cli":
                await conn.execute("""
                    GRANT SELECT(id,username,is_platform_admin,must_change_password,status,
                        deleted_at,auth_version,failed_login_count,last_login_at)
                        ON users TO qa_app;
                    GRANT SELECT(action,resource_id,result) ON audit_logs TO qa_app;
                """)
            else:
                await conn.execute("GRANT SELECT ON users, audit_logs TO qa_app")


@pytest.fixture
def admin_db(pg_bin: Path, request):
    with _managed_postgres(pg_bin, case="mode_b_admin") as owner:
        migrate(owner, "empty", "upgrade", "0007", case="mode_b_admin")
        secret = registered_password(owner, case="mode_b_admin")
        asyncio.run(_prepare(owner.sandbox, secret, getattr(request, "param", "empty")))
        assert set(owner.sandbox.passwords) == {"qa_app"}
        yield owner.sandbox
    assert owner.state == "released"
    assert not owner.record.parent.exists()


async def _verify_access(conn, *, limited=False):
    async with conn.transaction(readonly=True):
        rows = await conn.fetch("""
            SELECT c.relname, a.attname,
                has_column_privilege(c.oid,a.attnum,'SELECT'),
                has_column_privilege(c.oid,a.attnum,'INSERT'),
                has_column_privilege(c.oid,a.attnum,'UPDATE,REFERENCES')
                    OR has_table_privilege(c.oid,'DELETE')
            FROM pg_catalog.pg_class c JOIN pg_catalog.pg_attribute a ON a.attrelid=c.oid
            WHERE c.relnamespace='public'::regnamespace AND c.relkind='r'
                AND a.attnum>0 AND NOT a.attisdropped
        """)
    writable = {
        "users": {"username", "password_hash", "is_platform_admin", "must_change_password"},
        "user_roles": {"user_id", "role_id"},
        "audit_logs": {"action", "resource_type", "resource_id", "result", "detail"},
    }
    readable = {"roles", "permissions", "role_permissions", *writable}
    for table, col, read, write, other in rows:
        allowed = table in readable
        if limited and table in _READ_COLUMNS:
            allowed = col in _READ_COLUMNS[table]
        if other or read != allowed or write != (col in writable.get(table, set())):
            raise IdentityError("bootstrap_permissions")


@pytest_asyncio.fixture
async def factory(admin_db):
    engine = create_async_engine(
        admin_db.url("qa_app"),
        poolclass=NullPool,
        hide_parameters=True,
        connect_args={"command_timeout": 5},
    )
    guard_pool(engine, admin_db.target, "qa_app", purpose="application")

    @event.listens_for(engine.sync_engine, "checkout")
    def check_access(dbapi_connection, connection_record, connection_proxy):
        dbapi_connection.run_async(_verify_access)

    try:
        yield async_sessionmaker(engine)
    finally:
        await engine.dispose()


async def _snapshot(factory):
    async with factory.begin() as check:
        users = (
            await check.execute(
                text(
                    "SELECT id,username,is_platform_admin,must_change_password,status,auth_version "
                    "FROM users"
                )
            )
        ).all()
        links = (
            await check.execute(
                text("SELECT user_id,code FROM user_roles JOIN roles ON role_id=roles.id")
            )
        ).all()
        logs = (
            await check.execute(
                text(
                    "SELECT action,resource_type,resource_id,result,actor_id,"
                    "actor_username,tenant_id,detail "
                    "FROM audit_logs ORDER BY created_at"
                )
            )
        ).all()
        return users, links, logs


async def test_first_and_repeat(factory):
    password = _password()
    assert await bootstrap_admin(factory, "lin", password) is BootstrapResult.CREATED
    users, links, logs = before = await _snapshot(factory)
    uid = users[0].id
    assert users == [(uid, "lin", True, True, "active", 1)]
    assert links == [(uid, "platform_admin")]
    assert logs == [
        (
            "user.bootstrap_admin",
            "user",
            uid,
            "success",
            None,
            None,
            None,
            {"role": "platform_admin"},
        )
    ]
    assert await bootstrap_admin(factory, "lin", _password()) is BootstrapResult.UNCHANGED
    assert await _snapshot(factory) == before
    async with factory.begin() as check:
        digest = await check.scalar(text("SELECT password_hash FROM users"))
    assert digest.startswith("$argon2id$")
    verified = await asyncio.to_thread(PasswordHasher().verify, digest, password.get_secret_value())
    assert verified
    assert await bootstrap_admin(factory, "other", _password()) is BootstrapResult.REFUSED
    users2, links2, logs2 = await _snapshot(factory)
    assert (users2, links2) == (users, links)
    assert len(logs2) == 2 and logs2[-1].detail == {"reason": "BOOTSTRAP_CLOSED"}


@pytest.mark.parametrize(
    "admin_db", ["missing", "disabled", "deleted", "unbound", "history"], indirect=True
)
async def test_never_repair_existing_data(factory):
    users, links, logs = await _snapshot(factory)
    assert await bootstrap_admin(factory, "lin", _password()) is BootstrapResult.REFUSED
    after_users, after_links, after_logs = await _snapshot(factory)
    assert (users, links) == (after_users, after_links)
    assert len(after_logs) == len(logs) + 1
    assert after_logs[-1].result == "failure" and after_logs[-1].resource_id is None
    assert after_logs[-1].actor_id is None and after_logs[-1].actor_username is None


@pytest.mark.parametrize("table", ["user_roles", "audit_logs"])
async def test_rollback(factory, table):
    # 仅对首个指定 INSERT 注入真实数据库错误，失败审计用另一事务。
    injected = False

    def interrupt(conn, cursor, statement, parameters, context, executemany):
        nonlocal injected
        if not injected and statement.startswith("INSERT INTO " + table):
            injected = True
            return "SELECT 1/0", ()
        return statement, parameters

    engine = factory.kw["bind"].sync_engine
    event.listen(engine, "before_cursor_execute", interrupt, retval=True)
    try:
        with pytest.raises(BootstrapError, match="已回滚"):
            await bootstrap_admin(factory, "lin", _password())
    finally:
        event.remove(engine, "before_cursor_execute", interrupt)
    users, links, logs = await _snapshot(factory)
    assert injected and not users and not links
    assert logs == [
        (
            "user.bootstrap_admin",
            "user",
            None,
            "failure",
            None,
            None,
            None,
            {"reason": "BOOTSTRAP_ROLLED_BACK"},
        )
    ]
    assert await bootstrap_admin(factory, "lin", _password()) is BootstrapResult.CREATED


async def test_concurrent_first_admin(factory):
    async def create(name):
        try:
            return await bootstrap_admin(factory, name, _password())
        except SeedBusy:
            return "busy"

    async with asyncio.timeout(20):
        results = await asyncio.gather(create("lin"), create("chen"))
    assert results.count(BootstrapResult.CREATED) == 1
    assert "busy" in results or BootstrapResult.REFUSED in results
    users, links, logs = await _snapshot(factory)
    assert len(users) == 1 and links == [(users[0].id, "platform_admin")]
    assert [log.resource_id for log in logs if log.result == "success"] == [users[0].id]


async def test_failed_audit_unavailable(factory):
    def interrupt(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO audit_logs"):
            return "SELECT 1/0", ()
        return statement, parameters

    engine = factory.kw["bind"].sync_engine
    event.listen(engine, "before_cursor_execute", interrupt, retval=True)
    try:
        with pytest.raises(BootstrapError, match="失败审计未确认"):
            await bootstrap_admin(factory, "lin", _password())
    finally:
        event.remove(engine, "before_cursor_execute", interrupt)
    assert not any(await _snapshot(factory))


async def test_lost_commit_confirmation(factory):
    # 在真实提交之后、服务拿到返回值之前抛错，模拟客户端未能确认结果。
    class Unconfirmed(Session):
        pass

    @event.listens_for(Unconfirmed, "after_commit")
    def lose_reply(session):
        raise SQLAlchemyError("unconfirmed")

    uncertain = async_sessionmaker(factory.kw["bind"], sync_session_class=Unconfirmed)
    with pytest.raises(BootstrapError, match="结果未确认"):
        await bootstrap_admin(uncertain, "lin", _password())
    users, links, logs = await _snapshot(factory)
    assert len(users) == 1 and links == [(users[0].id, "platform_admin")]
    assert [log.result for log in logs] == ["success"]
    assert await bootstrap_admin(factory, "lin", _password()) is BootstrapResult.UNCHANGED


@pytest.mark.parametrize("admin_db", ["cli"], indirect=True)
def test_cli_pipe_with_limited_role(admin_db, monkeypatch, capsys):
    url = admin_db.url("qa_app")
    for key in ("APP_DB_USER", "APP_DB_PASSWORD", "APP_DB_NAME", "APP_DB_HOST"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))

    def guarded(target, **kwargs):
        if target != url or kwargs["echo"] or not kwargs["hide_parameters"]:
            raise IdentityError("admin_target")
        engine = create_async_engine(target, **kwargs)
        guard_pool(engine, admin_db.target, "qa_app", purpose="application")

        @event.listens_for(engine.sync_engine, "checkout")
        def check_access(dbapi_connection, connection_record, connection_proxy):
            dbapi_connection.run_async(lambda c: _verify_access(c, limited=True))

        return engine

    monkeypatch.setattr(seed, "create_async_engine", guarded)
    for message in ("首个管理员已创建，已设置首次改密标记。", "已有初始管理员，未验证或更改密码。"):
        read, write = os.pipe()
        with os.fdopen(write, "wb") as sink:
            sink.write(("lin\n" + _password().get_secret_value() + "\n").encode())
        with os.fdopen(read, "r", encoding="utf8") as source:
            monkeypatch.setattr(sys, "stdin", source)
            assert seed.main(["--admin"]) == 0
        out, err = capsys.readouterr()
        assert out.strip() == message and not err
