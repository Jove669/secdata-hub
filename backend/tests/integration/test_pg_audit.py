"""TC-AUTH-041：模式 B，独立连接核对真实登录审计与业务提交边界。"""

import asyncio
from pathlib import Path
from uuid import UUID

import pytest
import pytest_asyncio
from sqlalchemy import event, select, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.models.audit_log import AuditLog
from app.models.user import User
from app.services.audit import AuditWriteError, LoginOutcome, record_login
from tests.conftest import requires_integration
from tests.pg_identity import IdentityError, guard_pool
from tests.pg_migration import check_schema
from tests.pg_migration_runner import migrate, registered_password
from tests.pg_sandbox import _managed_postgres, _session

pytestmark = [pytest.mark.integration, requires_integration]
ACCOUNT = UUID(int=58)


async def _prepare_audit(db, secret):
    async with _session(
        db.port, db.target.database, "qa_migrate", {"qa_migrate": secret}, db.target.cluster_name
    ) as conn:
        await check_schema(conn, db.target, "0007")
        async with conn.transaction():
            # 仅在刚迁移的空库准备合成账号。应用无法读取密码列或修改已有审计。
            await conn.execute(
                "INSERT INTO users(id, username, password_hash) VALUES ($1, 'lin', 'fixture')",
                ACCOUNT,
            )
            await conn.execute("""
                GRANT SELECT(id, username, failed_login_count), UPDATE(failed_login_count)
                    ON users TO qa_app;
                GRANT SELECT, INSERT ON audit_logs TO qa_app;
            """)


@pytest.fixture
def audit_db(pg_bin: Path):
    with _managed_postgres(pg_bin, case="mode_b_audit") as owner:
        migrate(owner, "empty", "upgrade", "0007", case="mode_b_audit")
        secret = registered_password(owner, case="mode_b_audit")
        asyncio.run(_prepare_audit(owner.sandbox, secret))
        assert set(owner.sandbox.passwords) == {"qa_app"}
        yield owner.sandbox
    assert owner.state == "released"
    assert not owner.record.parent.exists()


async def _verify_access(conn):
    # 按实际列核对权限，表级授权也会体现在列权限中。误授一列也不能开始测试。
    async with conn.transaction(readonly=True):
        rows = await conn.fetch("""
            SELECT c.relname, a.attname, privilege
            FROM pg_catalog.pg_class c
            JOIN pg_catalog.pg_attribute a ON a.attrelid=c.oid
            CROSS JOIN unnest(ARRAY['SELECT','INSERT','UPDATE','REFERENCES']) AS privilege
            WHERE c.relnamespace='public'::regnamespace AND c.relkind='r'
                AND a.attnum>0 AND NOT a.attisdropped
                AND has_column_privilege(c.oid, a.attnum, privilege)
        """)
        deletable = await conn.fetchval("""
            SELECT EXISTS(SELECT FROM pg_catalog.pg_class
                WHERE relnamespace='public'::regnamespace AND relkind='r'
                AND has_table_privilege(oid, 'DELETE'))
        """)
    allowed = {
        ("audit_logs", col.name, privilege)
        for col in AuditLog.__table__.columns
        for privilege in ("SELECT", "INSERT")
    }
    allowed.update(
        {
            ("users", "id", "SELECT"),
            ("users", "username", "SELECT"),
            ("users", "failed_login_count", "SELECT"),
            ("users", "failed_login_count", "UPDATE"),
        }
    )
    if deletable or {tuple(row) for row in rows} != allowed:
        raise IdentityError("audit_permissions")


@pytest_asyncio.fixture
async def audit_engine(audit_db):
    engine = create_async_engine(
        audit_db.url("qa_app"),
        poolclass=NullPool,
        connect_args={"command_timeout": 5},
        hide_parameters=True,
    )
    guard_pool(engine, audit_db.target, "qa_app", purpose="application")

    @event.listens_for(engine.sync_engine, "checkout")
    def check_access(dbapi_connection, connection_record, connection_proxy):
        dbapi_connection.run_async(_verify_access)

    try:
        yield engine
    finally:
        await engine.dispose()


@pytest.mark.parametrize(
    ("outcome", "target", "commit"),
    [
        (LoginOutcome.SUCCESS, ACCOUNT, True),
        (LoginOutcome.INVALID_CREDENTIALS, ACCOUNT, True),
        (LoginOutcome.INVALID_CREDENTIALS, None, True),
        (LoginOutcome.SUCCESS, ACCOUNT, False),
    ],
)
async def test_login_visibility(audit_engine, outcome, target, commit):
    async with (
        asyncio.timeout(15),
        audit_engine.connect() as writer,
        audit_engine.connect() as observer,
        AsyncSession(bind=writer) as session,
    ):
        pid = text("SELECT pg_backend_pid()")
        count = text("SELECT failed_login_count FROM users WHERE id=:uid").bindparams(uid=ACCOUNT)
        events = select(AuditLog.__table__)
        async with observer.begin():
            observer_pid = await observer.scalar(pid)
        # 预设一次历史失败，让清零与累计都能被观察到。这里只模拟业务改动。
        async with session.begin():
            await session.execute(
                text("UPDATE users SET failed_login_count=1 WHERE id=:uid"), {"uid": ACCOUNT}
            )
        await session.begin()
        assert await session.scalar(pid) != observer_pid
        success = outcome is LoginOutcome.SUCCESS
        expected = 0 if success else 2 if target else 1
        if target is not None:
            await session.execute(
                text("UPDATE users SET failed_login_count=:n WHERE id=:uid"),
                {"n": expected, "uid": target},
            )
            # 直接使用驱动返回的编号，防止手工 UUID 掩盖真实查询的类型差异。
            target = await session.scalar(select(User.id).where(User.id == target))
            assert isinstance(target, UUID) and target == ACCOUNT
        audit_id = await record_login(session, outcome=outcome, user_id=target)
        assert isinstance(audit_id, UUID)
        assert await session.scalar(count) == expected
        assert await session.scalar(select(AuditLog.id)) == audit_id
        # 写端已经能读到本事务的新行，另一条物理连接必须仍看到旧状态。
        async with observer.begin():
            assert await observer.scalar(count) == 1
            assert (await observer.execute(events)).all() == []
        if commit:
            await session.commit()
        else:
            await session.rollback()
        async with observer.begin():
            assert await observer.scalar(count) == (expected if commit else 1)
            rows = (await observer.execute(events)).mappings().all()
            if not commit:
                assert rows == []
                return
            (row,) = rows
            assert row["id"] == audit_id and row["created_at"].tzinfo is not None
            assert row["action"] == "auth.login" and row["resource_type"] == "user"
            assert row["result"] == ("success" if success else "failure")
            assert row["actor_id"] == (ACCOUNT if success else None)
            assert row["actor_username"] == ("lin" if success else None)
            assert row["resource_id"] == target
            assert row["tenant_id"] is row["ip_address"] is row["user_agent"] is None
            assert row["detail"] == (None if success else {"reason": "AUTH_INVALID_CREDENTIALS"})


async def test_unverified_target_rolls_back(audit_engine):
    async with AsyncSession(audit_engine) as session:
        with pytest.raises(AuditWriteError):
            async with session.begin():
                await session.execute(
                    text("UPDATE users SET failed_login_count=1 WHERE id=:uid"), {"uid": ACCOUNT}
                )
                await record_login(session, outcome=LoginOutcome.SUCCESS, user_id=UUID(int=0))
    async with audit_engine.connect() as observer:
        assert await observer.scalar(text("SELECT failed_login_count FROM users")) == 0
        assert (await observer.execute(select(AuditLog.id))).all() == []
