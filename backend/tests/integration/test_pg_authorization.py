"""P1-09、11、12：真实 PostgreSQL 复核请求范围和撤权锁序，只在进程内挂载路由。"""

import asyncio
import secrets
from unittest.mock import AsyncMock
from uuid import UUID

import httpx
import pytest
import pytest_asyncio
from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse
from pydantic import SecretBytes
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.api.v1.permissions import require_permission
from app.api.v1.users import users_router
from app.main import create_app
from app.repositories import audit
from app.repositories import authorization as store
from app.repositories import users as directory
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
            if variant == "directory":
                # 仅读取者不获得邮件、密码、锁定计数或软删除写权限。
                await conn.execute("""
                    UPDATE users SET display_name='小林' WHERE username='lin';
                    UPDATE users SET status='disabled' WHERE username='other';
                    UPDATE users SET status='locked', failed_login_count=5,locked_at=now()
                        WHERE username='empty';
                    INSERT INTO users(username,password_hash,deleted_at)
                        VALUES ('bravo-only','unusable',NULL),('deleted','unusable',now());
                    INSERT INTO tenant_members(user_id,tenant_id,role_id)
                        SELECT u.id,t.id,r.id FROM users u,tenants t,roles r
                        WHERE r.code='customer_viewer' AND (
                            (u.username='bravo-only' AND t.code='bravo')
                            OR (u.username='deleted' AND t.code='alpha')
                        );
                """)
            await conn.execute("""
                INSERT INTO roles(code,name,scope,is_system)
                    VALUES ('drift','Unexpected','tenant',true);
                GRANT SELECT(id,username,display_name,status,deleted_at,auth_version,
                    must_change_password,is_platform_admin),
                    UPDATE(is_platform_admin,status,auth_version) ON users TO qa_app;
                GRANT SELECT(id,action,actor_id,actor_username,tenant_id,resource_type,
                    resource_id,result,detail),
                    INSERT(action,actor_id,actor_username,tenant_id,resource_type,resource_id,
                           result,detail) ON audit_logs TO qa_app;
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
    fields = "action actor_id actor_username tenant_id resource_type resource_id result detail"
    columns = {
        "SELECT": {
            "audit_logs": "id " + fields,
            "users": (
                "id username display_name status deleted_at auth_version "
                "must_change_password is_platform_admin"
            ),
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
        "INSERT": {"audit_logs": fields, "tenant_members": "id user_id tenant_id role_id"},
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


# 只注册进程内测试入口。用合成写入和查询回执核对事务，不提供用户或成员管理接口。
TENANTS = "/api/v1/tenants"
USERS = "/api/v1/users"


def _client(factory, handle):
    app = FastAPI()

    def register(method, path, op):
        dependency = require_permission(op, factory=factory, secret=KEY, handle=handle)

        @app.api_route(path, methods=[method])
        async def deliver(result=Depends(dependency)):
            return result

    register("GET", USERS, Operation.USERS)
    register("GET", TENANTS + "/{tenantId}", Operation.TENANT_READ)
    register("PATCH", TENANTS + "/{tenantId}", Operation.TENANT_UPDATE)
    register("PATCH", TENANTS + "/{tenantId}/members/{memberId}", Operation.MEMBER_UPDATE)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def _headers(uid=LIN):
    return {"Authorization": "Bearer " + _token(uid).get_secret_value()}


async def _logs(factory):
    async with factory() as session:
        rows = await session.execute(
            text(
                "SELECT actor_id,actor_username,tenant_id,action,resource_type,resource_id,result,"
                "detail FROM audit_logs"
            )
        )
        return rows.all()


def _error(response, status, code):
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert "private-marker" not in response.text


async def _business(session, ctx, body):
    if ctx.operation is Operation.TENANT_UPDATE:
        await session.execute(
            text("UPDATE tenants SET name='changed' WHERE id=:id"), {"id": ctx.tenant_id}
        )
    if ctx.operation is Operation.MEMBER_UPDATE:
        await session.execute(
            text(
                "UPDATE tenant_members SET role_id=(SELECT id FROM roles WHERE code='mssp_admin') "
                "WHERE tenant_id=:t AND id=:m AND removed_at IS NULL"
            ),
            {"t": ctx.tenant_id, "m": ctx.target_member_id},
        )
    return JSONResponse({"platform": ctx.via_platform})


async def test_permission_platform_success(factory):
    async with _client(factory, _business) as client:
        headers = _headers(ADMIN)
        assert (await client.get(f"{TENANTS}/{A}", headers=headers)).json() == {"platform": False}
        assert await _logs(factory) == []
        assert (await client.get(f"{TENANTS}/{C}", headers=headers)).json() == {"platform": True}
        assert await _logs(factory) == [
            (
                ADMIN,
                "admin",
                C,
                "tenant.read",
                "tenant",
                C,
                "success",
                {"scope": "platform", "reason": "COMPLETED"},
            )
        ]
        assert (await client.get(USERS, headers=headers)).json() == {"platform": True}
        logs = await _logs(factory)
        assert len(logs) == 2
        assert (
            ADMIN,
            "admin",
            None,
            "users.list",
            "user",
            None,
            "success",
            {"scope": "platform", "reason": "COMPLETED"},
        ) in logs
        response = await client.get(USERS, params={"tenantId": str(C)}, headers=headers)
        assert response.json() == {"platform": True}
        assert (
            ADMIN,
            "admin",
            C,
            "users.list",
            "user",
            None,
            "success",
            {"scope": "platform", "reason": "COMPLETED"},
        ) in await _logs(factory)


@pytest.mark.parametrize("scope_db", ["split"], indirect=True)
async def test_permission_platform_denial(factory):
    handle = AsyncMock()
    async with _client(factory, handle) as client:
        headers = _headers(ADMIN)
        for child in (FOREIGN, UUID(int=99)):
            response = await client.patch(f"{TENANTS}/{B}/members/{child}", headers=headers)
            _error(response, 403, "AUTHZ_FORBIDDEN")
        assert (
            await _logs(factory)
            == [
                (
                    ADMIN,
                    "admin",
                    B,
                    "member.update",
                    "member",
                    None,
                    "failure",
                    {"scope": "tenant", "reason": "AUTHZ_FORBIDDEN"},
                )
            ]
            * 2
        )
        _error(
            await client.get(USERS, params={"tenantId": str(A)}, headers=headers),
            403,
            "AUTHZ_FORBIDDEN",
        )
        assert (
            ADMIN,
            "admin",
            A,
            "users.list",
            "user",
            None,
            "failure",
            {"scope": "tenant", "reason": "AUTHZ_FORBIDDEN"},
        ) in await _logs(factory)
    handle.assert_not_called()


async def test_permission_role_change(factory):
    path = f"{TENANTS}/{A}"
    headers = _headers(OTHER)
    async with _client(factory, _business) as client:
        _error(await client.patch(path, headers=headers), 403, "AUTHZ_FORBIDDEN")
        response = await client.patch(f"{path}/members/{CHILD}", headers=_headers())
        assert response.status_code == 200
        assert (
            LIN,
            "lin",
            A,
            "member.update",
            "member",
            CHILD,
            "success",
            {
                "scope": "member",
                "reason": "COMPLETED",
                "from": "customer_viewer",
                "to": "mssp_admin",
            },
        ) in await _logs(factory)
        assert (await client.patch(path, headers=headers)).status_code == 200
        async with factory.begin() as session:
            await session.execute(
                text(
                    "UPDATE tenant_members SET role_id=(SELECT id FROM roles "
                    "WHERE code='customer_viewer') WHERE id=:id"
                ),
                {"id": CHILD},
            )
        _error(await client.patch(path, headers=headers), 403, "AUTHZ_FORBIDDEN")
        async with factory.begin() as session:
            await session.execute(
                text("UPDATE tenants SET status='disabled' WHERE id=:id"), {"id": A}
            )
        assert (await client.get(path, headers=_headers())).status_code == 200
        _error(await client.patch(path, headers=_headers()), 400, "INVALID_STATE_TRANSITION")
    logs = await _logs(factory)
    assert len(logs) == 5
    assert sum(row.actor_id == OTHER and row.result == "failure" for row in logs) == 2
    assert (
        LIN,
        "lin",
        A,
        "tenant.update",
        "tenant",
        A,
        "failure",
        {"scope": "tenant", "reason": "INVALID_STATE_TRANSITION"},
    ) in logs


async def test_permission_invalid_targets(factory):
    handle = AsyncMock()
    path = f"{TENANTS}/{A}"
    async with _client(factory, handle) as client:
        _error(await client.patch(path, content=b"{"), 401, "AUTH_REQUIRED")
        assert await _logs(factory) == [
            (
                None,
                None,
                None,
                "tenant.update",
                "tenant",
                None,
                "failure",
                {"scope": "unverified", "reason": "AUTH_REQUIRED"},
            )
        ]
        _error(
            await client.get(path, headers=_headers(RESTRICTED)), 403, "PASSWORD_CHANGE_REQUIRED"
        )
        assert any(
            row.actor_id == RESTRICTED and row.detail["reason"] == "PASSWORD_CHANGE_REQUIRED"
            for row in await _logs(factory)
        )
        invalid = _headers(RESTRICTED)
        async with factory.begin() as session:
            await session.execute(
                text("UPDATE users SET auth_version=2 WHERE id=:id"), {"id": RESTRICTED}
            )
        _error(await client.get(path, headers=invalid), 401, "AUTH_TOKEN_REVOKED")
        assert any(
            row.actor_id is None and row.detail["reason"] == "AUTH_TOKEN_REVOKED"
            for row in await _logs(factory)
        )
        headers = _headers()
        _error(
            await client.get(f"{USERS}?tenantId={A}&tenantId={A}", headers=headers),
            400,
            "VALIDATION_ERROR",
        )
        _error(
            await client.patch(
                path, headers=headers, json={"x": [{"tenant_id": "private-marker"}]}
            ),
            400,
            "VALIDATION_ERROR",
        )
        for child in (FOREIGN, UUID(int=99)):
            _error(
                await client.patch(f"{path}/members/{child}", headers=headers),
                404,
                "RESOURCE_NOT_FOUND",
            )
        _error(
            await client.get(f"{TENANTS}/{UUID(int=99)}", headers=_headers(ADMIN)),
            404,
            "RESOURCE_NOT_FOUND",
        )
    logs = await _logs(factory)
    assert len(logs) == 8 and "private-marker" not in str(logs)
    assert [row for row in logs if row.action == "member.update"] == [
        (
            LIN,
            "lin",
            A,
            "member.update",
            "member",
            None,
            "failure",
            {"scope": "tenant", "reason": "RESOURCE_NOT_FOUND"},
        )
    ] * 2
    assert (
        ADMIN,
        "admin",
        None,
        "tenant.read",
        "tenant",
        None,
        "failure",
        {"scope": "unverified", "reason": "RESOURCE_NOT_FOUND"},
    ) in logs
    handle.assert_not_called()


@pytest.mark.parametrize("stage", ["business", "response", "audit", "denial", "commit"])
async def test_permission_failure(factory, monkeypatch, stage):
    async def fault(session, *args, **kwargs):
        await session.execute(text("SELECT 1/0"))

    async def handle(session, ctx, body):
        response = await _business(session, ctx, body)
        if stage == "business":
            await fault(session)
        if stage == "response":
            return JSONResponse({"error": "private-marker"}, status_code=400)
        return response

    def lost_ack(session):
        raise RuntimeError("private-marker")

    failure = AsyncMock(side_effect=fault)
    if stage in ("audit", "denial"):
        monkeypatch.setattr(audit, "insert_operation", failure)
    if stage == "commit":
        event.listen(Session, "after_commit", lost_ack)
    try:
        async with _client(factory, handle) as client:
            response = await client.patch(
                f"{TENANTS}/{A}", headers=_headers(OTHER if stage == "denial" else LIN)
            )
            _error(response, 503, "DEPENDENCY_UNAVAILABLE")
    finally:
        if stage == "commit":
            event.remove(Session, "after_commit", lost_ack)
    assert await _name(factory) == ("changed" if stage == "commit" else "alpha")
    logs = await _logs(factory)
    if stage in ("audit", "denial"):
        failure.assert_awaited_once()
        assert logs == []
    else:
        confirmed = stage == "commit"
        assert logs == [
            (
                LIN,
                "lin",
                A,
                "tenant.update",
                "tenant",
                A,
                "success" if confirmed else "failure",
                {
                    "scope": "member",
                    "reason": "COMPLETED" if confirmed else "DEPENDENCY_UNAVAILABLE",
                },
            )
        ]


async def test_permission_query_rollback(factory, monkeypatch):
    async def fault(session, *args, **kwargs):
        await session.execute(text("SELECT 1/0"))

    handle = AsyncMock()
    monkeypatch.setattr(store, "grants", fault)
    async with _client(factory, handle) as client:
        response = await client.patch(f"{TENANTS}/{A}", headers=_headers(ADMIN))
        _error(response, 503, "DEPENDENCY_UNAVAILABLE")
    handle.assert_not_called()
    assert await _logs(factory) == [
        (
            ADMIN,
            "admin",
            None,
            "tenant.update",
            "tenant",
            None,
            "failure",
            {"scope": "unverified", "reason": "DEPENDENCY_UNAVAILABLE"},
        )
    ]


def _users_client(factory):
    app = create_app()
    app.include_router(users_router(factory, KEY))
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def _page(response, names, *, total, number=1, size=20, platform=False):
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json; charset=utf-8"
    body = response.json()
    assert set(body) == {"data", "page", "meta"}
    assert body["page"] == {
        "page": number,
        "pageSize": size,
        "total": total,
        "totalPages": (total + size - 1) // size,
    }
    assert set(body["meta"]) == {"requestId", "traceId"}
    assert body["meta"]["requestId"] == response.headers["x-request-id"]
    assert UUID(body["meta"]["traceId"]).version == 4
    assert [row["username"] for row in body["data"]] == names
    keys = {"id", "username", "displayName"}
    if platform:
        keys.add("status")
    assert all(set(row) == keys for row in body["data"])
    return body


@pytest.mark.parametrize("scope_db", ["directory"], indirect=True)
async def test_users_pages(factory):
    headers = {**_headers(), "X-Request-Id": "req-list-70"}
    params = {"tenantId": str(A), "pageSize": 2}
    async with _users_client(factory) as client:
        first = _page(
            await client.get(USERS, params=params, headers=headers),
            ["lin", "other"],
            total=3,
            size=2,
        )
        assert first["data"] == [
            {"id": str(LIN), "username": "lin", "displayName": "小林"},
            {"id": str(OTHER), "username": "other", "displayName": None},
        ]
        assert first["meta"]["requestId"] == "req-list-70"
        second = _page(
            await client.get(USERS, params={**params, "page": 2}, headers=headers),
            ["admin"],
            total=3,
            size=2,
            number=2,
        )
        assert second["meta"]["traceId"] != first["meta"]["traceId"]
        for page, size in ((3, 2), (2147483647, 100)):
            response = await client.get(
                USERS, params={**params, "page": page, "pageSize": size}, headers=headers
            )
            _page(response, [], total=3, size=size, number=page)
    assert await _logs(factory) == []


@pytest.mark.parametrize("scope_db", ["directory"], indirect=True)
async def test_users_platform_and_tenant(factory):
    headers = _headers(ADMIN)
    async with _users_client(factory) as client:
        response = await client.get(USERS, headers=headers)
        body = response.json()
        assert response.status_code == 200
        expected = ["lin", "other", "admin", "empty", "restricted", "bravo-only"]
        # 新建的乙公司用户使用随机 UUID，平台排序以实际 UUID 为准。
        assert sorted(row["username"] for row in body["data"]) == sorted(expected)
        assert [row["id"] for row in body["data"]] == sorted(row["id"] for row in body["data"])
        _page(response, [row["username"] for row in body["data"]], total=6, platform=True)
        statuses = {row["username"]: row["status"] for row in body["data"]}
        assert statuses["other"] == "disabled" and statuses["empty"] == "locked"
        _page(
            await client.get(USERS, headers=headers, params={"tenantId": str(A)}),
            ["lin", "other", "admin"],
            total=3,
        )
        response = await client.get(USERS, headers=headers, params={"tenantId": str(B)})
        names = [row["username"] for row in response.json()["data"]]
        assert sorted(names) == ["bravo-only", "lin", "other"]
        _page(response, names, total=3)
        _page(await client.get(USERS, headers=headers, params={"tenantId": str(C)}), [], total=0)
    logs = await _logs(factory)
    assert len(logs) == 3 and {row.tenant_id for row in logs} == {None, B, C}
    assert all(
        row.actor_id == ADMIN
        and row.action == "users.list"
        and row.result == "success"
        and row.detail == {"scope": "platform", "reason": "COMPLETED"}
        for row in logs
    )


async def test_users_membership_changes(factory):
    headers = _headers()
    path = f"{USERS}?tenantId={A}"
    async with _users_client(factory) as client:
        _page(await client.get(path, headers=headers), ["lin", "other", "admin"], total=3)
        async with factory.begin() as session:
            await _remove(session, CHILD)
        _page(await client.get(path, headers=headers), ["lin", "admin"], total=2)
        _page(
            await client.get(f"{USERS}?tenantId={B}", headers=_headers(ADMIN)),
            ["lin", "other"],
            total=2,
        )
        async with factory.begin() as session:
            await session.execute(
                text(
                    "INSERT INTO tenant_members(id,user_id,tenant_id,role_id) "
                    "SELECT :m,:u,:t,id FROM roles WHERE code='customer_viewer'"
                ),
                {"m": UUID(int=80), "u": OTHER, "t": A},
            )
        _page(await client.get(path, headers=headers), ["lin", "other", "admin"], total=3)
        async with factory.begin() as session:
            await _remove(session, MA)
        response = await client.get(path, headers=headers)
        _error(response, 403, "TENANT_SCOPE_DENIED")
        assert "data" not in response.json() and "page" not in response.json()


@pytest.mark.parametrize("scope_db", ["split"], indirect=True)
async def test_users_denied_and_validation(factory):
    headers = _headers(ADMIN)
    async with _users_client(factory) as client:
        _page(
            await client.get(USERS, headers=headers),
            ["lin", "other", "admin", "empty", "restricted"],
            total=5,
            platform=True,
        )
        for uid, query in ((ADMIN, f"tenantId={A}"), (LIN, ""), (LIN, f"tenantId={B}")):
            response = await client.get(f"{USERS}?{query}", headers=_headers(uid))
            _error(response, 403, "AUTHZ_FORBIDDEN")
            assert set(response.json()) == {"error", "meta"}
        for query in (
            "page=0",
            "pageSize=101",
            "page=1&page=1",
            "pageSize=2&pageSize=1",
            "page=2147483648",
            f"tenantId={A}&tenantId={A}",
            "scope=all",
        ):
            response = await client.get(f"{USERS}?{query}", headers=_headers())
            _error(response, 400, "VALIDATION_ERROR")
            assert response.json()["meta"] == {"requestId": response.headers["x-request-id"]}
        _error(await client.get(f"{USERS}?page=0"), 401, "AUTH_REQUIRED")
    logs = await _logs(factory)
    assert len(logs) == 12 and sum(row.result == "success" for row in logs) == 1
    assert any(
        row.actor_id == ADMIN
        and row.tenant_id == A
        and row.result == "failure"
        and row.detail["reason"] == "AUTHZ_FORBIDDEN"
        for row in logs
    )


@pytest.mark.parametrize("stage", ["sql", "audit", "model", "runtime", "model_audit"])
async def test_users_failure(factory, monkeypatch, stage):
    async def fault(session, *args, **kwargs):
        await session.execute(text("SELECT 1/0"))

    if stage == "sql":
        monkeypatch.setattr(directory, "platform_users", fault)
    if stage in {"audit", "model_audit"}:
        monkeypatch.setattr(audit, "insert_operation", fault)
    if stage in {"model", "model_audit"}:
        # 让响应缺失必需字段，不得把原始错误或不完整的结果发出去。
        monkeypatch.setattr(
            directory,
            "platform_users",
            AsyncMock(return_value=(1, [{"username": "private-marker"}])),
        )
    if stage == "runtime":
        monkeypatch.setattr(
            directory, "platform_users", AsyncMock(side_effect=RuntimeError("private-marker"))
        )

    async with _users_client(factory) as client:
        response = await client.get(USERS, headers=_headers(ADMIN))
    if stage in {"model", "runtime"}:
        _error(response, 500, "INTERNAL_ERROR")
    else:
        _error(response, 503, "DEPENDENCY_UNAVAILABLE")
    assert set(response.json()) == {"error", "meta"}
    assert response.json()["meta"] == {"requestId": response.headers["x-request-id"]}
    logs = await _logs(factory)
    if stage in {"audit", "model_audit"}:
        assert logs == []
    else:
        assert logs == [
            (
                ADMIN,
                "admin",
                None,
                "users.list",
                "user",
                None,
                "failure",
                {"scope": "platform", "reason": response.json()["error"]["code"]},
            )
        ]
