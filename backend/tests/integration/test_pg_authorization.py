"""P1-11：真实 PostgreSQL 复核请求范围和撤权锁序，不注册业务路由。"""

import asyncio
import secrets
from uuid import UUID

import pytest
import pytest_asyncio
from pydantic import SecretBytes
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.repositories import authorization as store
from app.services.access import AccessError, Identity, issue_access
from app.services.authorization import Operation, ScopeError, request_scope
from app.services.role_seed import expected_catalog
from tests.conftest import requires_integration
from tests.pg_identity import IdentityError, guard_pool
from tests.pg_migration import check_schema
from tests.pg_migration_runner import migrate, registered_password
from tests.pg_sandbox import _managed_postgres, _session

pytestmark = [pytest.mark.integration, requires_integration]
LIN, OTHER, ADMIN, EMPTY, RESTRICTED = (UUID(int=i) for i in range(1, 6))
A, B, C = (UUID(int=i) for i in range(11, 14))
MA, MB, CHILD, FOREIGN, PA = (UUID(int=i) for i in range(21, 26))
KEY = SecretBytes(secrets.token_bytes(32))


async def _prepare(db, secret, variant):
    async with _session(
        db.port, db.target.database, "qa_migrate", {"qa_migrate": secret}, db.target.cluster_name
    ) as conn:
        await check_schema(conn, db.target, "0007")
        async with conn.transaction():
            # 只用迁移身份准备合成行。测试应用没有字典写权限。
            roles, perms, grants = expected_catalog()
            await conn.executemany(
                "INSERT INTO roles(code,name,scope,is_system) VALUES($1,$2,$3,$4)", list(roles)
            )
            await conn.executemany(
                "INSERT INTO permissions(code,resource,action) VALUES($1,$2,$3)", list(perms)
            )
            if variant == "split":
                grants.remove(("platform_admin", "member:read"))
                grants.remove(("platform_admin", "member:write"))
                grants.remove(("mssp_admin", "user:read"))
                grants.add(("customer_viewer", "tenant:write"))
            await conn.executemany(
                """
                INSERT INTO role_permissions SELECT r.id,p.id FROM roles r,permissions p
                WHERE r.code=$1 AND p.code=$2
            """,
                list(grants),
            )
            await conn.executemany(
                """
                INSERT INTO users(id,username,password_hash,is_platform_admin,must_change_password)
                VALUES ($1,$2,'unusable',$3,$4)
            """,
                [
                    (uid, name, uid == ADMIN, uid == RESTRICTED)
                    for uid, name in (
                        (LIN, "lin"),
                        (OTHER, "other"),
                        (ADMIN, "admin"),
                        (EMPTY, "empty"),
                        (RESTRICTED, "restricted"),
                    )
                ],
            )
            await conn.executemany(
                "INSERT INTO tenants(id,code,name) VALUES($1,$2,$2)",
                [(A, "alpha"), (B, "bravo"), (C, "charlie")],
            )
            await conn.execute(
                "INSERT INTO user_roles SELECT $1,id FROM roles WHERE code='platform_admin'", ADMIN
            )
            await conn.executemany(
                """
                INSERT INTO tenant_members(id,tenant_id,user_id,role_id)
                SELECT $1,$2,$3,id FROM roles WHERE code=$4
            """,
                [
                    (MA, A, LIN, "mssp_admin"),
                    (MB, B, LIN, "customer_viewer"),
                    (CHILD, A, OTHER, "customer_viewer"),
                    (FOREIGN, B, OTHER, "customer_viewer"),
                    (PA, A, ADMIN, "mssp_admin"),
                ],
            )
            await conn.execute("""
                INSERT INTO roles(code,name,scope,is_system)
                    VALUES ('drift','Unexpected','tenant',true);
                GRANT SELECT(id,status,deleted_at,auth_version,must_change_password,
                    is_platform_admin),
                    UPDATE(is_platform_admin,status,auth_version) ON users TO qa_app;
                GRANT SELECT(id,status,deleted_at,name), UPDATE(status,name) ON tenants TO qa_app;
                GRANT SELECT(id,user_id,tenant_id,role_id,removed_at),
                    UPDATE(role_id,removed_at,removed_by),INSERT(id,user_id,tenant_id,role_id)
                    ON tenant_members TO qa_app;
                GRANT SELECT(user_id,role_id),UPDATE(role_id) ON user_roles TO qa_app;
                GRANT SELECT(id,code,scope,is_system) ON roles TO qa_app;
                GRANT SELECT(id,code) ON permissions TO qa_app;
                GRANT SELECT(role_id,permission_id) ON role_permissions TO qa_app;
            """)


@pytest.fixture
def scope_db(pg_bin, request):
    case = "mode_b_scope"
    with _managed_postgres(pg_bin, case=case) as owner:
        migrate(owner, "empty", "upgrade", "0007", case=case)
        asyncio.run(
            _prepare(
                owner.sandbox,
                registered_password(owner, case=case),
                getattr(request, "param", "normal"),
            )
        )
        assert set(owner.sandbox.passwords) == {"qa_app"}
        yield owner.sandbox
    assert owner.state == "released" and not owner.record.parent.exists()


async def _verify(conn):
    async with conn.transaction(readonly=True):
        rows = await conn.fetch("""
            SELECT c.relname,a.attname,priv
            FROM pg_catalog.pg_class c JOIN pg_catalog.pg_attribute a ON a.attrelid=c.oid
            CROSS JOIN unnest(ARRAY['SELECT','INSERT','UPDATE','REFERENCES']) AS priv
            WHERE c.relnamespace='public'::regnamespace AND c.relkind='r'
              AND a.attnum>0 AND NOT a.attisdropped AND has_column_privilege(c.oid,a.attnum,priv)
        """)
        extra = await conn.fetchval("""
            SELECT EXISTS(SELECT FROM pg_catalog.pg_class WHERE relnamespace='public'::regnamespace
                AND relkind='r' AND has_table_privilege(oid,'DELETE,TRUNCATE,TRIGGER'))
        """)
    columns = {
        "SELECT": {
            "users": "id status deleted_at auth_version must_change_password is_platform_admin",
            "tenants": "id status deleted_at name",
            "tenant_members": "id user_id tenant_id role_id removed_at",
            "user_roles": "user_id role_id",
            "roles": "id code scope is_system",
            "permissions": "id code",
            "role_permissions": "role_id permission_id",
        },
        "UPDATE": {
            "users": "is_platform_admin status auth_version",
            "tenants": "status name",
            "tenant_members": "role_id removed_at removed_by",
            "user_roles": "role_id",
        },
        "INSERT": {"tenant_members": "id user_id tenant_id role_id"},
    }
    expected = {
        (table, col, priv)
        for priv, items in columns.items()
        for table, names in items.items()
        for col in names.split()
    }
    if extra or {tuple(row) for row in rows} != expected:
        raise IdentityError("scope_permissions")


@pytest_asyncio.fixture
async def factory(scope_db):
    engine = create_async_engine(
        scope_db.url("qa_app"),
        poolclass=NullPool,
        hide_parameters=True,
        connect_args={"command_timeout": 10},
    )
    guard_pool(engine, scope_db.target, "qa_app", purpose="application")

    @event.listens_for(engine.sync_engine, "checkout")
    def check_access(dbapi_connection, connection_record, connection_proxy):
        dbapi_connection.run_async(_verify)

    try:
        yield async_sessionmaker(engine)
    finally:
        await engine.dispose()


def _token(uid=LIN):
    return issue_access(Identity(uid, 1, uid == RESTRICTED), KEY)


def _scope(factory, token, op, tenant=None, child=None, *, body=None):
    path, query = {}, []
    if tenant is not None:
        if op is Operation.USERS:
            query.append(("tenantId", str(tenant)))
        else:
            path["tenantId"] = tenant
    if child is not None:
        path["memberId"] = child
    return request_scope(
        factory, token=token, secret=KEY, operation=op, path=path, query=query, body=body
    )


async def _reject(factory, token, code, *args, **kwargs):
    with pytest.raises((ScopeError, AccessError), match=f"^{code}$"):
        async with _scope(factory, token, *args, **kwargs):
            pytest.fail("意外放行")


async def _remove(session, member_id):
    await session.execute(
        text("UPDATE tenant_members SET removed_at=now(),removed_by=:u WHERE id=:m"),
        {"u": ADMIN, "m": member_id},
    )


async def _name(factory):
    async with factory.begin() as session:
        return await session.scalar(text("SELECT name FROM tenants WHERE id=:t"), {"t": A})


async def test_current_membership_and_scope(factory):
    token = _token()
    async with _scope(factory, token, Operation.USERS, A) as (_, ctx):
        assert (ctx.actor_id, ctx.tenant_id, ctx.actor_member_id, ctx.role) == (
            LIN,
            A,
            MA,
            "mssp_admin",
        )
        assert ctx.required == {"member:read", "user:read"} and not ctx.via_platform
    async with _scope(factory, token, Operation.TENANT_READ, B) as (_, ctx):
        assert ctx.tenant_id == B and ctx.actor_member_id == MB and ctx.role == "customer_viewer"
    await _reject(factory, token, "AUTHZ_FORBIDDEN", Operation.USERS)
    await _reject(factory, token, "AUTHZ_FORBIDDEN", Operation.USERS, B)
    await _reject(factory, token, "TENANT_SCOPE_DENIED", Operation.TENANT_READ, C)
    await _reject(factory, _token(EMPTY), "AUTHZ_FORBIDDEN", Operation.TENANT_READ, A)
    await _reject(
        factory,
        _token(RESTRICTED),
        "PASSWORD_CHANGE_REQUIRED",
        Operation.USERS,
        A,
        body={"tenantId": str(A)},
    )
    await _reject(
        factory,
        token,
        "VALIDATION_ERROR",
        Operation.TENANT_UPDATE,
        A,
        body={"items": [{"tenant_id": str(B)}]},
    )
    async with _scope(factory, token, Operation.TENANT_UPDATE, A) as (_, ctx):
        assert ctx.role == "mssp_admin"
    async with factory.begin() as session:
        await session.execute(
            text(
                "UPDATE tenant_members SET role_id=(SELECT id FROM roles "
                "WHERE code='customer_viewer') "
                "WHERE id=:m"
            ),
            {"m": MA},
        )
    await _reject(factory, token, "AUTHZ_FORBIDDEN", Operation.TENANT_UPDATE, A)
    async with factory.begin() as session:
        await _remove(session, MA)
    await _reject(factory, token, "TENANT_SCOPE_DENIED", Operation.TENANT_READ, A)
    async with _scope(factory, token, Operation.TENANT_READ, B) as (_, ctx):
        assert ctx.actor_member_id == MB
    replacement = UUID(int=99)
    async with factory.begin() as session:
        await session.execute(
            text("""INSERT INTO tenant_members(id,tenant_id,user_id,role_id)
            SELECT :m,:t,:u,id FROM roles WHERE code='delivery_engineer'"""),
            {"m": replacement, "t": A, "u": LIN},
        )
    async with _scope(factory, token, Operation.TENANT_READ, A) as (_, ctx):
        assert ctx.actor_member_id == replacement and ctx.role == "delivery_engineer"
    await _reject(factory, token, "AUTHZ_FORBIDDEN", Operation.TENANT_UPDATE, A)
    assert await _name(factory) == "alpha"


async def test_member_belongs_to_path(factory):
    token = _token()
    async with factory.begin() as session:
        for tenant, expected in ((A, {MA, CHILD}), (B, {MB})):
            rows = await store.members(session, tenant, LIN, CHILD, lock=False)
            assert {row.id for row in rows} == expected
    async with _scope(factory, token, Operation.MEMBER_UPDATE, A, CHILD) as (_, ctx):
        assert ctx.target_member_id == CHILD and ctx.actor_member_id == MA
    for member in (FOREIGN, UUID(int=88)):
        await _reject(factory, token, "RESOURCE_NOT_FOUND", Operation.MEMBER_UPDATE, A, member)
    async with factory.begin() as session:
        await _remove(session, CHILD)
    await _reject(factory, token, "RESOURCE_NOT_FOUND", Operation.MEMBER_UPDATE, A, CHILD)
    async with factory.begin() as session:
        rows = await store.members(session, B, LIN, FOREIGN, lock=False)
        assert {m.id for m in rows} == {MB, FOREIGN}


async def test_platform_requires_flag_binding_and_grants(factory):
    admin = _token(ADMIN)
    async with _scope(factory, admin, Operation.USERS) as (_, ctx):
        assert ctx.tenant_id is None and ctx.via_platform and ctx.required == {"user:read"}
    async with _scope(factory, admin, Operation.TENANT_UPDATE, C) as (_, ctx):
        assert ctx.via_platform and ctx.actor_member_id is None and ctx.tenant_id == C
    async with _scope(factory, admin, Operation.USERS, A) as (_, ctx):
        assert not ctx.via_platform and ctx.actor_member_id == PA
    async with factory.begin() as session:
        await session.execute(
            text("UPDATE users SET is_platform_admin=NOT is_platform_admin WHERE id IN (:a,:e)"),
            {"a": ADMIN, "e": EMPTY},
        )
    for token in (admin, _token(EMPTY)):
        await _reject(factory, token, "AUTHZ_FORBIDDEN", Operation.USERS)
    async with factory.begin() as session:
        await session.execute(text("UPDATE tenants SET status='disabled' WHERE id=:id"), {"id": A})
    async with _scope(factory, _token(), Operation.TENANT_READ, A) as (_, ctx):
        assert ctx.tenant_id == A
    await _reject(factory, _token(), "INVALID_STATE_TRANSITION", Operation.TENANT_UPDATE, A)
    await _reject(factory, _token(OTHER), "AUTHZ_FORBIDDEN", Operation.TENANT_UPDATE, A)


@pytest.mark.parametrize("scope_db", ["split"], indirect=True)
async def test_permissions_do_not_combine(factory):
    # 平台只剩 user:read，甲的成员角色只有 member:read，二者相加才满足。
    admin = _token(ADMIN)
    async with _scope(factory, admin, Operation.USERS) as (_, ctx):
        assert ctx.via_platform
    await _reject(factory, admin, "AUTHZ_FORBIDDEN", Operation.USERS, A)
    await _reject(factory, admin, "AUTHZ_FORBIDDEN", Operation.USERS, C)
    await _reject(factory, _token(), "AUTHZ_FORBIDDEN", Operation.TENANT_UPDATE, B)


async def test_unknown_role_is_not_an_active_grant(factory):
    async with factory.begin() as session:
        await session.execute(
            text(
                "UPDATE tenant_members SET role_id=(SELECT id FROM roles WHERE code='drift') "
                "WHERE user_id=:u"
            ),
            {"u": LIN},
        )
    await _reject(factory, _token(), "AUTHZ_FORBIDDEN", Operation.TENANT_READ, A)


@pytest.mark.parametrize("scope_db", ["split"], indirect=True)
async def test_platform_missing_grant_does_not_disclose_member(factory):
    for member in (FOREIGN, UUID(int=88)):
        await _reject(factory, _token(LIN), "AUTHZ_FORBIDDEN", Operation.MEMBER_UPDATE, B, member)
        await _reject(factory, _token(ADMIN), "AUTHZ_FORBIDDEN", Operation.MEMBER_UPDATE, B, member)


async def _blocked(factory):
    async with asyncio.timeout(7):
        while True:
            async with factory.begin() as observer:
                waiting = await observer.scalar(
                    text("""
                    SELECT count(*) FROM pg_stat_activity
                    WHERE datname=current_database() AND usename=current_user
                      AND cardinality(pg_blocking_pids(pid))>0
                """)
                )
            if waiting == 1:
                return
            await asyncio.sleep(0.02)


@pytest.mark.parametrize("remove_first", [True, False])
async def test_sensitive_write_and_removal(factory, remove_first):
    token = _token()
    held, release = asyncio.Event(), asyncio.Event()

    async def pause():
        held.set()
        await release.wait()

    async def remove():
        async with factory.begin() as session:
            # 只争用调用人的成员行，不能用其他锁掩盖漏锁该行的实现。
            await _remove(session, MA)
            if remove_first:
                await pause()

    async def edit():
        try:
            async with _scope(factory, token, Operation.TENANT_UPDATE, A) as (session, ctx):
                if not remove_first:
                    await pause()
                # 仅在一次性库写入观察标记，不代表实际 PATCH 端点或审计已接入。
                await session.execute(
                    text("UPDATE tenants SET name='changed' WHERE id=:t"), {"t": ctx.tenant_id}
                )
        except ScopeError as exc:
            return str(exc)
        return "changed"

    async with asyncio.timeout(20), asyncio.TaskGroup() as tasks:
        first = tasks.create_task(remove() if remove_first else edit())
        await held.wait()
        second = tasks.create_task(edit() if remove_first else remove())
        await _blocked(factory)
        assert await _name(factory) == "alpha"
        release.set()
    result = second if remove_first else first
    assert result.result() == ("TENANT_SCOPE_DENIED" if remove_first else "changed")
    assert await _name(factory) == ("alpha" if remove_first else "changed")
    await _reject(factory, token, "TENANT_SCOPE_DENIED", Operation.TENANT_UPDATE, A)
    async with _scope(factory, token, Operation.TENANT_READ, B) as (_, ctx):
        assert ctx.actor_member_id == MB


async def test_locked_target_requires_current_token(factory, monkeypatch):
    # 只锁子目标，令调用人完成身份与权限检查后再等待。
    from app.services import access

    monkeypatch.setattr(access, "time", lambda: 1000)
    token = _token()
    async with asyncio.timeout(20), asyncio.TaskGroup() as tasks, factory.begin() as owner:
        await owner.execute(
            text("SELECT id FROM tenant_members WHERE id=:m FOR UPDATE"), {"m": CHILD}
        )
        tasks.create_task(
            _reject(factory, token, "AUTH_TOKEN_EXPIRED", Operation.MEMBER_UPDATE, A, CHILD)
        )
        await _blocked(factory)
        monkeypatch.setattr(access, "time", lambda: 1900)
    async with _scope(factory, _token(), Operation.MEMBER_UPDATE, A, CHILD) as (_, ctx):
        assert ctx.target_member_id == CHILD


async def test_authorization_query_failure_no_cached_grant(factory, monkeypatch):
    token = _token()
    async with _scope(factory, token, Operation.TENANT_UPDATE, A) as (_, ctx):
        assert ctx.tenant_id == A

    async def fail(session, *args):
        await session.execute(text("SELECT 1/0"))

    monkeypatch.setattr(store, "grants", fail)
    await _reject(factory, token, "DEPENDENCY_UNAVAILABLE", Operation.TENANT_UPDATE, A)
    assert await _name(factory) == "alpha"


async def test_business_exception_rolls_back_in_same_session(factory):
    with pytest.raises(RuntimeError, match="^business_rejected$"):
        async with _scope(factory, _token(), Operation.TENANT_UPDATE, A) as (session, ctx):
            await session.execute(
                text("UPDATE tenants SET name='pending' WHERE id=:t"), {"t": ctx.tenant_id}
            )
            assert await _name(factory) == "alpha"
            raise RuntimeError("business_rejected")
    assert await _name(factory) == "alpha"
