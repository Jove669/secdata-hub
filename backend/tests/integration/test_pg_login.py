"""TC-AUTH-006、007、031、042～046、054、055、061、065、067、TC-LOG-013 的服务层部分。

含退出 TC-AUTH-068、本人改密 TC-AUTH-069、请求来源 TC-AUTH-070，每例新建模式 B 独立库。
"""

import asyncio
import secrets
from collections import Counter
from datetime import timedelta
from hashlib import sha256
from ipaddress import ip_address
from unittest.mock import AsyncMock, Mock
from uuid import UUID

import pytest
import pytest_asyncio
from argon2 import PasswordHasher
from argon2.profiles import RFC_9106_LOW_MEMORY
from fastapi import Request
from pydantic import SecretBytes, SecretStr
from sqlalchemy import event, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.api.v1 import csrf as csrf_api
from app.core.config import Settings
from app.services import access, audit, login, logout, password_change, refresh
from app.services.access import AccessError, Action, Identity, authenticate
from app.services.audit import LoginOutcome
from app.services.login import LoginUnavailable, Verified
from app.services.refresh import Refreshed, RefreshUnavailable, Rejected
from tests.conftest import requires_integration
from tests.pg_identity import IdentityError, guard_pool
from tests.pg_migration import check_schema
from tests.pg_migration_runner import migrate, registered_password
from tests.pg_sandbox import _managed_postgres, _session

pytestmark = [pytest.mark.integration, requires_integration]
LIN = UUID(int=61)
OTHER = UUID(int=62)
RIGHT = SecretStr(secrets.token_urlsafe(32))
WRONG = SecretStr(secrets.token_urlsafe(32))
INVALID = LoginOutcome.INVALID_CREDENTIALS
LOCKED = LoginOutcome.ACCOUNT_LOCKED


async def _prepare(db, secret):
    hasher = PasswordHasher.from_parameters(RFC_9106_LOW_MEMORY)
    digest = await asyncio.to_thread(hasher.hash, RIGHT.get_secret_value())
    async with _session(
        db.port, db.target.database, "qa_migrate", {"qa_migrate": secret}, db.target.cluster_name
    ) as conn:
        await check_schema(conn, db.target, "0007")
        async with conn.transaction():
            await conn.execute(
                """
                INSERT INTO users(id,username,password_hash,must_change_password,failed_login_count,
                                  status,deleted_at,is_platform_admin) VALUES
                ($1,'lin',$3,true,4,'active',NULL,true),
                ($2,'other',$3,false,0,'active',NULL,false),
                (gen_random_uuid(),'off',$3,false,0,'disabled',NULL,false),
                (gen_random_uuid(),'gone',$3,false,0,'active',now(),false),
                (gen_random_uuid(),'broken','invalid',false,0,'active',NULL,false)
            """,
                LIN,
                OTHER,
                digest,
            )
            # 两个登录族，同一族号还出现在另一用户下。历史撤销不能被覆盖。
            await conn.execute(
                """
                INSERT INTO refresh_tokens
                    (user_id,token_hash,family_id,expires_at,revoked_at,revoked_reason)
                VALUES ($1,repeat('a',64),$1,now()+interval '1 day',NULL,NULL),
                       ($1,repeat('b',64),$2,now()+interval '1 day',NULL,NULL),
                       ($1,repeat('c',64),$1,now()+interval '1 day',now(),'rotated'),
                       ($2,repeat('d',64),$1,now()+interval '1 day',NULL,NULL)
            """,
                LIN,
                OTHER,
            )
            await conn.execute("""
                GRANT SELECT(id,username,password_hash,must_change_password,auth_version,status,
                    failed_login_count,deleted_at,locked_at,last_login_at),
                    UPDATE(failed_login_count,locked_at,status,auth_version,last_login_at,updated_at,
                           password_hash,must_change_password)
                    ON users TO qa_app;
                GRANT SELECT(id,user_id,family_id,token_hash,issued_at,expires_at,parent_id,
                             replaced_by_id,revoked_at,revoked_reason),
                    INSERT(user_id,family_id,token_hash,issued_at,expires_at,parent_id),
                    UPDATE(revoked_at,revoked_reason,replaced_by_id)
                    ON refresh_tokens TO qa_app;
                GRANT SELECT, INSERT
                    (action,resource_type,resource_id,actor_id,actor_username,result,detail,ip_address,user_agent)
                    ON audit_logs TO qa_app;
            """)


@pytest.fixture
def login_db(pg_bin):
    case = "mode_b_login"
    with _managed_postgres(pg_bin, case=case) as owner:
        migrate(owner, "empty", "upgrade", "0007", case=case)
        asyncio.run(_prepare(owner.sandbox, registered_password(owner, case=case)))
        assert set(owner.sandbox.passwords) == {"qa_app"}
        yield owner.sandbox
    assert owner.state == "released" and not owner.record.parent.exists()


async def _verify_access(conn):
    async with conn.transaction(readonly=True):
        rows = await conn.fetch("""
            SELECT c.relname, a.attname,
                has_column_privilege(c.oid,a.attnum,'SELECT'),
                has_column_privilege(c.oid,a.attnum,'INSERT'),
                has_column_privilege(c.oid,a.attnum,'UPDATE'),
                has_column_privilege(c.oid,a.attnum,'REFERENCES')
                    OR has_table_privilege(c.oid,'DELETE,TRUNCATE')
            FROM pg_catalog.pg_class c JOIN pg_catalog.pg_attribute a ON a.attrelid=c.oid
            WHERE c.relnamespace='public'::regnamespace AND c.relkind='r'
                AND a.attnum>0 AND NOT a.attisdropped
        """)
    reads = {
        "users": {
            "id",
            "username",
            "password_hash",
            "must_change_password",
            "auth_version",
            "status",
            "failed_login_count",
            "deleted_at",
            "locked_at",
            "last_login_at",
        },
        "refresh_tokens": {
            "id",
            "user_id",
            "family_id",
            "token_hash",
            "issued_at",
            "expires_at",
            "parent_id",
            "replaced_by_id",
            "revoked_at",
            "revoked_reason",
        },
    }
    writes = {
        "users": {
            "password_hash",
            "must_change_password",
            "failed_login_count",
            "locked_at",
            "status",
            "auth_version",
            "last_login_at",
            "updated_at",
        },
        "refresh_tokens": {"revoked_at", "revoked_reason", "replaced_by_id"},
    }
    audit_fields = {
        "action",
        "resource_type",
        "resource_id",
        "actor_id",
        "actor_username",
        "result",
        "detail",
        "ip_address",
        "user_agent",
    }
    for table, col, read, add, change, other in rows:
        if (read, add, change, other) != (
            table == "audit_logs" or col in reads.get(table, set()),
            (table == "audit_logs" and col in audit_fields)
            or (
                table == "refresh_tokens"
                and col
                in {"user_id", "family_id", "token_hash", "issued_at", "expires_at", "parent_id"}
            ),
            col in writes.get(table, set()),
            False,
        ):
            raise IdentityError("login_permissions")


@pytest_asyncio.fixture
async def factory(login_db):
    engine = create_async_engine(
        login_db.url("qa_app"),
        poolclass=NullPool,
        hide_parameters=True,
        connect_args={"command_timeout": 10},
    )
    guard_pool(engine, login_db.target, "qa_app", purpose="application")

    @event.listens_for(engine.sync_engine, "checkout")
    def check_access(dbapi_connection, connection_record, connection_proxy):
        dbapi_connection.run_async(_verify_access)

    try:
        yield async_sessionmaker(engine)
    finally:
        await engine.dispose()


async def _state(factory, name="lin"):
    # NullPool 每次都用新的物理连接，不可能读到服务会话内未提交的对象。
    async with factory.begin() as check:
        user = (
            await check.execute(
                text("""
            SELECT status,failed_login_count,auth_version,locked_at,last_login_at
            FROM users WHERE username=:name
        """),
                {"name": name},
            )
        ).one()
        logs = (
            await check.execute(
                text("""
            SELECT action,result,resource_id,actor_id,actor_username,tenant_id,detail
            FROM audit_logs ORDER BY created_at
        """)
            )
        ).all()
        tokens = (
            await check.execute(
                text("""
            SELECT user_id,revoked_at,revoked_reason FROM refresh_tokens
        """)
            )
        ).all()
        return user, logs, Counter(tokens)


async def test_rejections_and_reset(factory):
    for name in ("missing", "gone", "LIN"):
        assert await login.login(factory, name, RIGHT) is INVALID
    assert await login.login(factory, "off", WRONG) is LOCKED
    assert await login.login(factory, "off", RIGHT) is LOCKED
    off, logs, _ = await _state(factory, "off")
    assert off == ("disabled", 0, 1, None, None)
    assert len(logs) == 5
    for i, row in enumerate(logs):
        assert row[:2] == ("auth.login", "failure")
        assert (row.resource_id is None) == (i < 3)
        assert row[3:6] == (None, None, None)
        assert row.detail == {"reason": (INVALID if i < 3 else LOCKED).value}

    for count in range(1, 5):
        assert await login.login(factory, "other", WRONG) is INVALID
        user, logs, _ = await _state(factory, "other")
        assert user == ("active", count, 1, None, None)
        assert len(logs) == 5 + count
        assert logs[-1] == (
            "auth.login",
            "failure",
            OTHER,
            None,
            None,
            None,
            {"reason": INVALID.value},
        )
    assert await login.login(factory, "other", RIGHT) == Verified(OTHER, 1, False)
    user, logs, _ = await _state(factory, "other")
    assert user[:4] == ("active", 0, 1, None) and user.last_login_at is not None
    assert logs[-1] == ("auth.login", "success", OTHER, OTHER, "other", None, None)


async def test_restricted_and_log_outage(factory, monkeypatch):
    _, _, before = await _state(factory)

    output = AsyncMock(side_effect=OSError("log unavailable"))
    monkeypatch.setattr(login, "get_logger", lambda: Mock(ainfo=output))
    assert await login.login(factory, "lin", RIGHT) == Verified(LIN, 1, True)
    user, logs, tokens = await _state(factory)
    assert user[:4] == ("active", 0, 1, None) and user.last_login_at is not None
    output.assert_awaited_once_with("login_processed")
    assert tokens == before
    assert logs == [("auth.login", "success", LIN, LIN, "lin", None, None)]


async def _wait_for_locks(factory, n):
    async with asyncio.timeout(7):
        while True:
            async with factory.begin() as check:
                waiting = await check.scalar(
                    text("""
                    SELECT count(*) FROM pg_stat_activity
                    WHERE datname=current_database() AND usename=current_user
                      AND cardinality(pg_blocking_pids(pid))>0
                """)
                )
            if waiting == n:
                return
            await asyncio.sleep(0.02)


async def test_fifth_attempt_is_serialized(factory):
    before = await _state(factory)
    async with asyncio.TaskGroup() as tasks, factory.begin() as blocker:
        await blocker.execute(text("SELECT id FROM users WHERE username='lin' FOR UPDATE"))
        attempts = [tasks.create_task(login.login(factory, "lin", WRONG)) for _ in range(2)]
        # 明确观测到两个真实锁等待，不能靠同时启动两个协程推测发生了竞争。
        await _wait_for_locks(factory, 2)
        assert await _state(factory) == before
    assert {task.result() for task in attempts} == {INVALID, LOCKED}
    user, logs, tokens = await _state(factory)
    assert (
        user[:3] == ("locked", 5, 2) and user.locked_at is not None and user.last_login_at is None
    )
    assert len(logs) == 3
    assert ("user.lock", "success", LIN, None, None, None, {"reason": "FAILED_LOGIN_LIMIT"}) in logs
    for reason in (INVALID, LOCKED):
        assert ("auth.login", "failure", LIN, None, None, None, {"reason": reason.value}) in logs
    expected = before[2].copy()
    del expected[LIN, None, None]
    expected[LIN, user.locked_at, "account_locked"] = 2
    assert tokens == expected
    assert await login.login(factory, "lin", RIGHT) is LOCKED
    after, logs, remaining = await _state(factory)
    assert after == user and remaining == tokens and len(logs) == 4


async def test_version_changes_while_verifying(factory):
    async with asyncio.TaskGroup() as tasks, factory.begin() as changer:
        await changer.execute(text("UPDATE users SET auth_version=2 WHERE username='lin'"))
        attempt = tasks.create_task(login.login(factory, "lin", RIGHT))
        await _wait_for_locks(factory, 1)
    assert attempt.result() is INVALID
    user, logs, _ = await _state(factory)
    assert user == ("active", 4, 2, None, None)
    assert logs == [("auth.login", "failure", LIN, None, None, None, {"reason": INVALID.value})]


@pytest.mark.parametrize(
    "password,operation",
    [(RIGHT, "insert_login"), (WRONG, "insert_login"), (WRONG, "insert_account_lock")],
)
async def test_audit_failure_rolls_back(factory, monkeypatch, password, operation):
    before = await _state(factory)

    reached = False

    async def reject(session, *args, **kwargs):
        nonlocal reached
        reached = True
        # 由真实 PostgreSQL 中止事务，检查此前的写入和先写的审计也全部回滚。
        await session.execute(text("SELECT 1/0"))

    monkeypatch.setattr(audit, operation, reject)
    with pytest.raises(LoginUnavailable):
        await login.login(factory, "lin", password)
    assert reached
    assert await _state(factory) == before


async def test_business_rollback_records_failure(factory, monkeypatch):
    before, _, tokens = await _state(factory)

    async def fail(session, *args):
        await session.execute(text("SELECT 1/0"))

    monkeypatch.setattr(login.store, "revoke_on_lock", fail)
    with pytest.raises(LoginUnavailable):
        await login.login(factory, "lin", WRONG)
    user, logs, remaining = await _state(factory)
    assert before == user and remaining == tokens
    assert logs == [
        ("auth.login", "failure", LIN, None, None, None, {"reason": "DEPENDENCY_UNAVAILABLE"})
    ]


async def test_unconfirmed_commit_never_adds_failure(factory):
    def lost_ack(session):
        raise SQLAlchemyError("lost acknowledgement")

    event.listen(Session, "after_commit", lost_ack)
    try:
        with pytest.raises(LoginUnavailable):
            await login.login(factory, "lin", WRONG)
    finally:
        event.remove(Session, "after_commit", lost_ack)
    user, logs, _ = await _state(factory)
    assert user[:3] == ("locked", 5, 2)
    assert len(logs) == 2 and {row.action for row in logs} == {"auth.login", "user.lock"}


async def test_bad_digest_not_counted(factory):
    with pytest.raises(LoginUnavailable):
        await login.login(factory, "broken", WRONG)
    user, logs, _ = await _state(factory, "broken")
    assert user == ("active", 0, 1, None, None)
    assert len(logs) == 1 and logs[0].detail == {"reason": "DEPENDENCY_UNAVAILABLE"}


@pytest.fixture
def access_key():
    return SecretBytes(secrets.token_bytes(32))


async def test_access_checks_current_version_each_request(factory, access_key):
    result = await login.login_with_access(factory, "other", RIGHT, secret=access_key)
    assert isinstance(result, login.SignedIn)
    token = result.access_token
    assert token.get_secret_value() not in repr(result)
    assert await authenticate(factory, token, access_key, Action.BUSINESS) == Identity(
        OTHER, 1, False
    )
    # 只改版本，不改令牌、用途或状态。缓存上次认证结果的实现会误放行。
    async with factory.begin() as change:
        await change.execute(text("UPDATE users SET auth_version=2 WHERE username='other'"))
    with pytest.raises(AccessError, match="^AUTH_TOKEN_REVOKED$"):
        await authenticate(factory, token, access_key, Action.BUSINESS)
    user, logs, _ = await _state(factory, "other")
    assert user.auth_version == 2 and user.last_login_at is not None
    assert logs == [("auth.login", "success", OTHER, OTHER, "other", None, None)]


async def test_password_change_scope_and_lock(factory, access_key):
    _, _, tokens = await _state(factory)
    result = await login.login_with_access(factory, "lin", RIGHT, secret=access_key)
    assert isinstance(result, login.SignedIn)
    assert result.refresh_token is None
    before = await _state(factory)
    assert before[2] == tokens
    for action in (Action.ME, Action.CHANGE_PASSWORD, Action.LOGOUT_WITHOUT_COOKIE):
        assert await authenticate(factory, result.access_token, access_key, action) == Identity(
            LIN, 1, True
        )
    for action in (Action.BUSINESS, Action.LOGOUT_ALL):
        with pytest.raises(AccessError, match="^PASSWORD_CHANGE_REQUIRED$"):
            await authenticate(factory, result.access_token, access_key, action)
    assert await _state(factory) == before
    # 复用真实登录失败路径，确认第 5 次的提交让之前仍在时效内的令牌失效。
    for _ in range(5):
        assert await login.login_with_access(factory, "lin", WRONG, secret=access_key) is INVALID
    with pytest.raises(AccessError, match="^AUTH_TOKEN_REVOKED$"):
        await authenticate(factory, result.access_token, access_key, Action.ME)
    with pytest.raises(AccessError, match="^AUTH_TOKEN_REVOKED$"):
        await authenticate(factory, result.access_token, access_key, Action.BUSINESS)
    user, _, _ = await _state(factory)
    assert user[:3] == ("locked", 5, 2)


async def test_signed_claims_cannot_override_account(factory, access_key):
    async with factory.begin() as session:
        ids = dict((await session.execute(text("SELECT username,id FROM users"))).all())
    # 合成签名正确但与现态矛盾的令牌，隔离用途、停用与软删除各自的影响。
    for name, restricted in [("other", True), ("lin", False), ("off", False), ("gone", False)]:
        token = access.issue_access(Identity(ids[name], 1, restricted), access_key)
        with pytest.raises(AccessError, match="^AUTH_TOKEN_REVOKED$"):
            await authenticate(factory, token, access_key, Action.ME)


async def test_access_query_failure_does_not_reuse_identity(factory, access_key, monkeypatch):
    token = access.issue_access(Identity(OTHER, 1, False), access_key)
    assert await authenticate(factory, token, access_key, Action.ME) == Identity(OTHER, 1, False)

    async def fail(session, user_id):
        await session.execute(text("SELECT 1/0"))

    monkeypatch.setattr(access, "read_state", fail)
    with pytest.raises(AccessError, match="^DEPENDENCY_UNAVAILABLE$"):
        await authenticate(factory, token, access_key, Action.ME)
    assert (await _state(factory))[1] == []


@pytest.mark.parametrize("stage", ["sign", "audit", "commit"])
async def test_no_token_on_failed_or_unconfirmed_login(factory, access_key, monkeypatch, stage):
    before = await _state(factory)
    sign = Mock(wraps=login.issue_access)
    monkeypatch.setattr(login, "issue_access", sign)

    async def reject(session, **kwargs):
        await session.execute(text("SELECT 1/0"))

    def lost_ack(session):
        raise SQLAlchemyError("lost acknowledgement")

    if stage == "sign":
        sign.side_effect = AccessError("DEPENDENCY_UNAVAILABLE")
    elif stage == "audit":
        monkeypatch.setattr(audit, "insert_login", reject)
    else:
        event.listen(Session, "after_commit", lost_ack)
    try:
        with pytest.raises(LoginUnavailable):
            await login.login_with_access(factory, "lin", RIGHT, secret=access_key)
    finally:
        if stage == "commit":
            event.remove(Session, "after_commit", lost_ack)
    sign.assert_called_once()
    user, logs, tokens = await _state(factory)
    assert tokens == before[2]
    if stage == "commit":
        assert user.failed_login_count == 0 and user.last_login_at is not None
        assert logs == [("auth.login", "success", LIN, LIN, "lin", None, None)]
    else:
        assert user == before[0]
        expected = (
            []
            if stage == "audit"
            else [
                (
                    "auth.login",
                    "failure",
                    LIN,
                    None,
                    None,
                    None,
                    {"reason": "DEPENDENCY_UNAVAILABLE"},
                )
            ]
        )
        assert logs == expected


async def _initial_record(factory, token):
    # 用摘要定位，结果不选回摘要。检查失败时不将原文或摘要放入断言消息。
    digest = sha256(token.get_secret_value().encode("ascii")).hexdigest()
    async with factory.begin() as check:
        row = (
            await check.execute(
                text("""
            SELECT user_id, family_id, issued_at, expires_at, parent_id, replaced_by_id,
                   revoked_at, revoked_reason
            FROM refresh_tokens WHERE token_hash=:digest
        """),
                {"digest": digest},
            )
        ).one()
    assert row.user_id == OTHER
    assert row.expires_at - row.issued_at == timedelta(days=7)
    assert row[4:] == (None, None, None, None)
    return row.family_id


async def test_two_logins_create_independent_families(factory, access_key):
    before = await _state(factory, "other")
    # 旧的纯判定入口与错密都不能创建新的刷新记录。
    assert await login.login(factory, "other", RIGHT) == Verified(OTHER, 1, False)
    assert await login.login_with_access(factory, "other", WRONG, secret=access_key) is INVALID
    assert (await _state(factory, "other"))[2] == before[2]
    families = set()
    for _ in range(2):
        signed = await login.login_with_access(factory, "other", RIGHT, secret=access_key)
        assert isinstance(signed, login.SignedIn)
        assert isinstance(signed.refresh_token, SecretStr)
        family = await _initial_record(factory, signed.refresh_token)
        assert family not in (LIN, OTHER) and family not in families
        families.add(family)
        user, logs, tokens = await _state(factory, "other")
        expected = before[2].copy()
        expected[OTHER, None, None] += len(families)
        assert tokens == expected and user.failed_login_count == 0
        assert len(logs) == 2 + len(families)
        assert logs[-1] == ("auth.login", "success", OTHER, OTHER, "other", None, None)


async def test_login_refresh_and_audit_visible_together(factory, access_key, monkeypatch):
    before = await _state(factory, "other")
    record = login.record_login

    async def inspect(session, **kwargs):
        result = await record(session, **kwargs)
        # 同一写事务已经有新凭证和成功审计，另一物理连接仍看不到任何变化。
        count = await session.scalar(text("SELECT count(*) FROM refresh_tokens"))
        assert count == sum(before[2].values()) + 1
        assert await session.scalar(text("SELECT count(*) FROM audit_logs")) == 1
        assert await _state(factory, "other") == before
        return result

    spy = AsyncMock(side_effect=inspect)
    monkeypatch.setattr(login, "record_login", spy)
    signed = await login.login_with_access(factory, "other", RIGHT, secret=access_key)
    spy.assert_awaited_once()
    assert isinstance(signed, login.SignedIn)
    await _initial_record(factory, signed.refresh_token)
    user, logs, tokens = await _state(factory, "other")
    assert user.last_login_at is not None and len(logs) == 1
    assert tokens[OTHER, None, None] == before[2][OTHER, None, None] + 1


async def test_digest_conflict_never_overwrites_or_retries(factory, access_key, monkeypatch):
    signed = await login.login_with_access(factory, "other", RIGHT, secret=access_key)
    original = await _initial_record(factory, signed.refresh_token)
    assert await login.login_with_access(factory, "other", WRONG, secret=access_key) is INVALID
    before, logs, tokens = await _state(factory, "other")
    # 仅替换本模块随机源，强制命中真实唯一约束，核对成功清零也被回滚。
    random = Mock()
    random.token_urlsafe.return_value = signed.refresh_token.get_secret_value()
    monkeypatch.setattr(refresh, "secrets", random)
    engine = factory.kw["bind"].sync_engine
    failures = []

    def track_error(context):
        # 仅记录是否发生驱动错误，不收集可能包含摘要的数据库异常内容。
        failures.append(True)

    event.listen(engine, "handle_error", track_error)
    try:
        with pytest.raises(LoginUnavailable):
            await login.login_with_access(factory, "other", RIGHT, secret=access_key)
    finally:
        event.remove(engine, "handle_error", track_error)
    assert not failures
    random.token_urlsafe.assert_called_once_with(32)
    user, after, remaining = await _state(factory, "other")
    assert user == before and user.failed_login_count == 1 and tokens == remaining
    assert await _initial_record(factory, signed.refresh_token) == original
    assert after == [
        *logs,
        ("auth.login", "failure", OTHER, None, None, None, {"reason": "DEPENDENCY_UNAVAILABLE"}),
    ]


@pytest.mark.parametrize("stage", ["audit", "commit"])
async def test_ordinary_login_failure_never_delivers_refresh(
    factory, access_key, monkeypatch, stage
):
    before = await _state(factory, "other")
    issued = AsyncMock(wraps=refresh.issue_initial_refresh)
    monkeypatch.setattr(login, "issue_initial_refresh", issued)

    async def reject(session, **kwargs):
        await session.execute(text("SELECT 1/0"))

    def lost_ack(session):
        raise SQLAlchemyError("lost acknowledgement")

    if stage == "audit":
        rejection = AsyncMock(side_effect=reject)
        monkeypatch.setattr(audit, "insert_login", rejection)
    else:
        event.listen(Session, "after_commit", lost_ack)
    try:
        with pytest.raises(LoginUnavailable):
            await login.login_with_access(factory, "other", RIGHT, secret=access_key)
    finally:
        if stage == "commit":
            event.remove(Session, "after_commit", lost_ack)
    issued.assert_awaited_once()
    after = await _state(factory, "other")
    if stage == "audit":
        rejection.assert_awaited_once()
        assert after == before
    else:
        # 提交已生效但调用方没有收到确认。不自动再建一族，也不补写假失败。
        user, logs, tokens = after
        expected = before[2].copy()
        expected[OTHER, None, None] += 1
        assert tokens == expected and user.last_login_at is not None
        assert logs == [("auth.login", "success", OTHER, OTHER, "other", None, None)]


PEER = ip_address("2001:db8::64")


async def _refresh(factory, key, token, *, ua=None, peer=PEER):
    return await refresh.rotate(factory, token, secret=key, peer_ip=peer, user_agent=ua)


async def _chain(factory, family):
    # 不选择原文和摘要。另一用户故意使用相同的族号，单独复查它未被改写。
    async with factory.begin() as session:
        return (
            await session.execute(
                text("""
            SELECT id,parent_id,replaced_by_id,revoked_reason,revoked_at,issued_at,expires_at
            FROM refresh_tokens WHERE user_id=:uid AND family_id=:family
            ORDER BY issued_at, id
        """),
                {"uid": OTHER, "family": family},
            )
        ).all()


async def _replays(factory):
    async with factory.begin() as session:
        return (
            await session.execute(
                text("""
            SELECT resource_type,resource_id,actor_id,actor_username,tenant_id,result,
                   detail,ip_address,user_agent
            FROM audit_logs WHERE action='auth.refresh_replay'
        """)
            )
        ).all()


async def _ordinary(factory, key):
    signed = await login.login_with_access(factory, "other", RIGHT, secret=key)
    return signed.refresh_token, await _initial_record(factory, signed.refresh_token)


async def test_rotation_same_cookie_serializes(factory, access_key, monkeypatch):
    original, family = await _ordinary(factory, access_key)
    before = await _chain(factory, family)
    alert = AsyncMock()
    monkeypatch.setattr(refresh, "alert", alert)
    async with asyncio.TaskGroup() as tasks, factory.begin() as blocker:
        await blocker.execute(text("SELECT id FROM users WHERE username='other' FOR UPDATE"))
        attempts = [
            tasks.create_task(
                _refresh(factory, access_key, original, ua="private-marker\r\nChrome/123")
            )
            for _ in range(2)
        ]
        await _wait_for_locks(factory, 2)
        # 两个调用都在等用户，凭证行此刻必须能被第三方直接锁住。
        await blocker.execute(
            text("SELECT id FROM refresh_tokens WHERE family_id=:f FOR UPDATE NOWAIT"),
            {"f": family},
        )
        assert await _chain(factory, family) == before

    results = [task.result() for task in attempts]
    assert results.count(Rejected.REUSED) == 1
    new = next(item for item in results if isinstance(item, Refreshed))
    alert.assert_awaited_once_with("refresh_replay")
    assert await authenticate(factory, new.access_token, access_key, Action.BUSINESS) == Identity(
        OTHER, 1, False
    )
    first, last = await _chain(factory, family)
    assert first.id == before[0].id and first.replaced_by_id == last.id
    assert first.revoked_reason == "rotated" and first.revoked_at == last.issued_at
    assert last.parent_id == first.id and last.replaced_by_id is None
    assert last.revoked_reason == "reuse_detected" and last.revoked_at >= last.issued_at
    assert last.expires_at - last.issued_at == timedelta(days=7)
    assert await _refresh(factory, access_key, new.refresh_token) is Rejected.REVOKED
    assert await _replays(factory) == [
        (
            "user",
            OTHER,
            None,
            None,
            None,
            "failure",
            {"reason": "REFRESH_TOKEN_REUSED", "family_id": str(family)},
            PEER,
            "other",
        )
    ]


async def test_rotation_old_expired_history_and_scope(factory, access_key, monkeypatch):
    # 给另一用户放入同族号的有效记录。另建一个同用户的独立族。
    independent, another = await _ordinary(factory, access_key)
    untouched = await _chain(factory, another)
    old = SecretStr(secrets.token_urlsafe(32))
    digest = sha256(old.get_secret_value().encode("ascii")).hexdigest()
    async with factory.begin() as session:
        await session.execute(
            text("""
            INSERT INTO refresh_tokens(user_id,family_id,token_hash,issued_at,expires_at)
            VALUES (:uid,:family,:digest,now()-interval '14 days',now()-interval '7 days')
        """),
            {"uid": OTHER, "family": LIN, "digest": digest},
        )
        await session.execute(
            text("""
            UPDATE refresh_tokens SET revoked_reason='rotated',revoked_at=now()-interval '10 days'
            WHERE token_hash=:digest
        """),
            {"digest": digest},
        )
    # 测试库已有 OTHER/LIN 和 LIN/LIN 两条未撤销记录。只应撤销前者。
    prior = await _state(factory)
    logger = Mock()
    logger.aerror = AsyncMock(side_effect=OSError("private-marker"))
    monkeypatch.setattr(refresh, "get_logger", lambda: logger)
    for count in (1, 2):
        assert await _refresh(factory, access_key, old) is Rejected.REUSED
        assert len(await _replays(factory)) == count
    logger.aerror.assert_awaited_with("refresh_replay")
    assert all(row.user_agent == "absent" for row in await _replays(factory))
    assert await _chain(factory, another) == untouched
    assert [row.revoked_reason for row in await _chain(factory, LIN)] == [
        "rotated",
        "reuse_detected",
    ]
    remaining = (await _state(factory))[2]
    assert {k: v for k, v in remaining.items() if k[0] == LIN} == {
        k: v for k, v in prior[2].items() if k[0] == LIN
    }
    rotated = await _refresh(factory, access_key, independent)
    assert isinstance(rotated, Refreshed)
    assert isinstance(await _refresh(factory, access_key, rotated.refresh_token), Refreshed)
    head, middle, tail = await _chain(factory, another)
    assert (head.replaced_by_id, tail.parent_id) == (middle.id, middle.id)
    assert (middle.parent_id, middle.replaced_by_id) == (head.id, tail.id)
    assert tail.revoked_at is None and middle.revoked_reason == "rotated"
    # 重放链首必须越过已轮转的中间记录撤销链尾，不能只检查直接后继。
    assert await _refresh(factory, access_key, independent) is Rejected.REUSED
    a, b, c = await _chain(factory, another)
    assert a == head and b == middle
    assert c.id == tail.id and c.revoked_reason == "reuse_detected" and c.revoked_at is not None
    assert len(await _replays(factory)) == 3


@pytest.mark.parametrize("rotate_first", [True, False])
async def test_rotation_competes_with_fifth_failure(factory, access_key, monkeypatch, rotate_first):
    token, family = await _ordinary(factory, access_key)
    async with factory.begin() as prep:
        await prep.execute(text("UPDATE users SET failed_login_count=4 WHERE username='other'"))
    before = await _chain(factory, family)
    module, name = (refresh, "mark_rotated") if rotate_first else (login.store, "revoke_on_lock")
    write = getattr(module, name)
    held, release = asyncio.Event(), asyncio.Event()

    async def pause(*args, **kwargs):
        await write(*args, **kwargs)
        held.set()
        await release.wait()

    monkeypatch.setattr(module, name, pause)
    async with asyncio.timeout(15), asyncio.TaskGroup() as tasks:

        def rotate():
            return tasks.create_task(_refresh(factory, access_key, token))

        def lock():
            return tasks.create_task(login.login(factory, "other", WRONG))

        first = rotate() if rotate_first else lock()
        await held.wait()
        second = lock() if rotate_first else rotate()
        await _wait_for_locks(factory, 1)
        assert await _chain(factory, family) == before
        release.set()
    rotation, locking = (first, second) if rotate_first else (second, first)
    # 第五次错密仍返回凭证错误，但必须已经锁定。下一次请求才返回账户锁定。
    assert locking.result() is INVALID
    logs = (await _state(factory, "other"))[1]
    assert (
        "user.lock",
        "success",
        OTHER,
        None,
        None,
        None,
        {"reason": "FAILED_LOGIN_LIMIT"},
    ) in logs
    assert ("auth.login", "failure", OTHER, None, None, None, {"reason": INVALID.value}) in logs
    assert await login.login(factory, "other", RIGHT) is LOCKED
    assert (await _state(factory, "other"))[0][:3] == ("locked", 5, 2)
    chain = await _chain(factory, family)
    if rotate_first:
        signed = rotation.result()
        assert isinstance(signed, Refreshed)
        assert [row.revoked_reason for row in chain] == ["rotated", "account_locked"]
        assert await _refresh(factory, access_key, signed.refresh_token) is Rejected.REVOKED
        with pytest.raises(AccessError, match="^AUTH_TOKEN_REVOKED$"):
            await authenticate(factory, signed.access_token, access_key, Action.BUSINESS)
        assert await _refresh(factory, access_key, token) is Rejected.REUSED
        assert len(await _replays(factory)) == 1
        assert await _chain(factory, family) == chain
    else:
        assert rotation.result() is Rejected.REVOKED
        assert [row.revoked_reason for row in chain] == ["account_locked"]
        assert await _replays(factory) == []


@pytest.mark.parametrize("stage", ["sign", "audit", "commit", "replay_commit"])
async def test_rotation_failure_boundaries(factory, access_key, monkeypatch, stage):
    token, family = await _ordinary(factory, access_key)
    if stage in ("audit", "replay_commit"):
        assert isinstance(await _refresh(factory, access_key, token), Refreshed)
    before = await _chain(factory, family)
    alert = AsyncMock()
    monkeypatch.setattr(refresh, "alert", alert)

    async def fail_audit(session, **kwargs):
        await session.execute(text("SELECT 1/0"))

    def lost_ack(session):
        raise SQLAlchemyError("private-marker")

    if stage == "sign":
        failure = Mock(side_effect=RuntimeError("private-marker"))
        monkeypatch.setattr(refresh, "issue_access", failure)
    elif stage == "audit":
        failure = AsyncMock(side_effect=fail_audit)
        monkeypatch.setattr(audit, "insert_refresh_failure", failure)
    else:
        event.listen(Session, "after_commit", lost_ack)
    try:
        with pytest.raises(RefreshUnavailable, match="^DEPENDENCY_UNAVAILABLE$"):
            await _refresh(factory, access_key, token, ua="Mozilla/5.0 Firefox/120")
    finally:
        if stage in ("commit", "replay_commit"):
            event.remove(Session, "after_commit", lost_ack)
    alert.assert_awaited_once_with("refresh_unavailable")
    after = await _chain(factory, family)
    logs = (await _state(factory, "other"))[1]
    if stage == "audit":
        failure.assert_awaited_once()
    if stage in ("audit", "sign"):
        failure.assert_called_once()
        assert before == after
    if stage == "sign":
        assert logs[1:] == [
            (
                "auth.refresh",
                "failure",
                OTHER,
                None,
                None,
                None,
                {"reason": "DEPENDENCY_UNAVAILABLE"},
            )
        ]
    elif stage == "replay_commit":
        assert len(logs) == 2 and logs[-1][0] == "auth.refresh_replay"
        assert (await _replays(factory))[0].user_agent == "firefox"
        assert after[-1].revoked_reason == "reuse_detected"
    else:
        assert len(logs) == 1
        if stage == "commit":
            assert [row.revoked_reason for row in after] == ["rotated", None]


async def test_rotation_non_replay_denials(factory, access_key):
    missing = SecretStr(secrets.token_urlsafe(32))
    assert await _refresh(factory, access_key, missing) is Rejected.INVALID
    for name, expected in (
        ("lin", Rejected.REVOKED),
        ("gone", Rejected.REVOKED),
        ("off", Rejected.REVOKED),
        ("other", Rejected.EXPIRED),
    ):
        raw = SecretStr(secrets.token_urlsafe(32))
        digest = sha256(raw.get_secret_value().encode("ascii")).hexdigest()
        async with factory.begin() as session:
            await session.execute(
                text("""
                INSERT INTO refresh_tokens(user_id,token_hash,family_id,expires_at)
                SELECT id,:digest,gen_random_uuid(),CASE WHEN username='other'
                    THEN now() ELSE now()+interval '1 day' END FROM users WHERE username=:name
            """),
                {"digest": digest, "name": name},
            )
        before = await _state(factory)
        assert await _refresh(factory, access_key, raw) is expected
        assert await _state(factory) == before
    original, family = await _ordinary(factory, access_key)
    assert isinstance(await _refresh(factory, access_key, original), Refreshed)
    prior = await _chain(factory, family)
    with pytest.raises(RefreshUnavailable):
        await _refresh(factory, access_key, original, peer=ip_address("fe80::1%private-marker"))
    assert await _chain(factory, family) == prior and await _replays(factory) == []


async def _logout(factory, key, cookie=None, bearer=None, *, origin=True, csrf=True):
    return await logout.logout(
        factory,
        cookie=cookie,
        bearer=bearer,
        secret=key,
        origin_valid=origin,
        csrf_valid=csrf,
        peer_ip=PEER,
        user_agent=None,
    )


async def _logout_logs(factory):
    async with factory.begin() as session:
        return (
            await session.execute(
                text("""
            SELECT resource_type,resource_id,actor_id,actor_username,result,detail,
                   tenant_id,ip_address,user_agent
            FROM audit_logs WHERE action='auth.logout' ORDER BY created_at
        """)
            )
        ).all()


def _logged(reason, target=None, actor=None, name=None, result="success"):
    return ("user", target, actor, name, result, {"reason": reason}, None, None, None)


async def test_logout_only_current_and_repeat(factory, access_key):
    first = await login.login_with_access(factory, "other", RIGHT, secret=access_key)
    cookie = first.refresh_token
    family = await _initial_record(factory, cookie)
    second, other_family = await _ordinary(factory, access_key)
    other = await _chain(factory, other_family)
    before = await _state(factory, "other")
    # 提供另一个账号的 Bearer，退出仍只能以 Cookie 定位。
    restricted = await login.login_with_access(factory, "lin", RIGHT, secret=access_key)
    assert await _logout(factory, access_key, cookie, restricted.access_token) is None
    (row,) = await _chain(factory, family)
    assert row.revoked_reason == "logout" and row.revoked_at is not None
    assert await _refresh(factory, access_key, cookie) is Rejected.REVOKED
    assert await _logout(factory, access_key, cookie) is None
    assert await _chain(factory, family) == [row]
    assert await _chain(factory, other_family) == other
    assert (await _state(factory, "other"))[0] == before[0]
    assert await _logout_logs(factory) == [
        _logged("CURRENT_REVOKED", OTHER, OTHER, "other"),
        _logged("NO_CHANGE", OTHER),
    ]
    assert await authenticate(factory, first.access_token, access_key, Action.BUSINESS) == Identity(
        OTHER, 1, False
    )
    assert isinstance(await _refresh(factory, access_key, second), Refreshed)


async def test_logout_bearer_identity_and_cookie_precedence(factory, access_key):
    ordinary = await login.login_with_access(factory, "other", RIGHT, secret=access_key)
    restricted = await login.login_with_access(factory, "lin", RIGHT, secret=access_key)
    before = (await _state(factory))[2]
    for value in (ordinary.access_token, restricted.access_token, SecretStr("private-marker")):
        assert await _logout(factory, access_key, bearer=value) is None
    assert await authenticate(factory, restricted.access_token, access_key, Action.ME) == Identity(
        LIN, 1, True
    )
    for cookie, origin, csrf in (
        (ordinary.refresh_token, False, True),
        (ordinary.refresh_token, True, False),
        (SecretStr(""), True, False),
    ):
        with pytest.raises(logout.LogoutError, match="^CSRF_TOKEN_INVALID$"):
            await _logout(
                factory, access_key, cookie, ordinary.access_token, origin=origin, csrf=csrf
            )
    for cookie in (SecretStr(""), SecretStr(secrets.token_urlsafe(32))):
        assert await _logout(factory, access_key, cookie, ordinary.access_token) is None
    with pytest.raises(logout.LogoutError, match="^AUTH_REQUIRED$"):
        await _logout(factory, access_key)
    assert (await _state(factory))[2] == before
    assert await _logout_logs(factory) == [
        _logged("BEARER_ONLY", OTHER, OTHER, "other"),
        _logged("BEARER_ONLY", LIN, LIN, "lin"),
        _logged("NO_CHANGE"),
        _logged("CSRF_TOKEN_INVALID", result="failure"),
        _logged("CSRF_TOKEN_INVALID", result="failure"),
        _logged("CSRF_TOKEN_INVALID", result="failure"),
        _logged("NO_CHANGE"),
        _logged("NO_CHANGE"),
        _logged("AUTH_REQUIRED", result="failure"),
    ]


async def test_logout_bearer_changed_while_waiting(factory, access_key):
    signed = await login.login_with_access(factory, "other", RIGHT, secret=access_key)
    async with asyncio.TaskGroup() as tasks, factory.begin() as blocker:
        await blocker.execute(text("UPDATE users SET auth_version=2 WHERE id=:id"), {"id": OTHER})
        attempt = tasks.create_task(_logout(factory, access_key, bearer=signed.access_token))
        await _wait_for_locks(factory, 1)
    assert attempt.result() is None
    assert await _logout_logs(factory) == [_logged("NO_CHANGE")]
    await _initial_record(factory, signed.refresh_token)


async def test_logout_history_and_scope(factory, access_key):
    # 测试库里 LIN/LIN 与 OTHER/LIN 已有相同族号。注入同号、已过期的旧记录。
    previous = (await _state(factory))[2]
    tokens = []
    async with factory.begin() as session:
        for _ in range(2):
            raw = SecretStr(secrets.token_urlsafe(32))
            tokens.append(raw)
            digest = sha256(raw.get_secret_value().encode("ascii")).hexdigest()
            await session.execute(
                text("""
                INSERT INTO refresh_tokens(user_id,family_id,token_hash,issued_at,expires_at)
                VALUES (:uid,:family,:digest,now()-interval '14 days',now()-interval '7 days')
            """),
                {"uid": OTHER, "family": LIN, "digest": digest},
            )
        await session.execute(
            text("""
            UPDATE refresh_tokens SET revoked_at=now()-interval '10 days',revoked_reason='rotated'
            WHERE token_hash=:digest
        """),
            {"digest": digest},
        )
    before = (await _state(factory))[2]
    assert await _logout(factory, access_key, tokens[0]) is None
    assert (await _state(factory))[2] == before
    with pytest.raises(logout.LogoutError, match="^CSRF_TOKEN_INVALID$"):
        await _logout(factory, access_key, tokens[1], csrf=False)
    assert (await _state(factory))[2] == before and not await _replays(factory)
    assert await _logout(factory, access_key, tokens[1]) is None
    after = (await _state(factory))[2]
    assert {k: v for k, v in after.items() if k[0] == LIN} == {
        k: v for k, v in previous.items() if k[0] == LIN
    }
    assert after[OTHER, None, None] == 0
    assert len(await _replays(factory)) == 1
    assert await _logout_logs(factory) == [
        _logged("NO_CHANGE", OTHER),
        _logged("CSRF_TOKEN_INVALID", result="failure"),
        _logged("REPLAY_HANDLED", OTHER),
    ]


@pytest.mark.parametrize("refresh_first", [True, False])
async def test_logout_and_rotation_lock_order(factory, access_key, monkeypatch, refresh_first):
    cookie, family = await _ordinary(factory, access_key)
    _, separate = await _ordinary(factory, access_key)
    untouched = await _chain(factory, separate)
    before = await _chain(factory, family)
    module, name = (refresh, "mark_rotated") if refresh_first else (logout, "revoke_current")
    write = getattr(module, name)
    held, release = asyncio.Event(), asyncio.Event()
    alert = AsyncMock()
    monkeypatch.setattr(logout, "alert", alert)

    async def pause(*args, **kwargs):
        await write(*args, **kwargs)
        held.set()
        await release.wait()

    monkeypatch.setattr(module, name, pause)
    first, second = (_refresh, _logout) if refresh_first else (_logout, _refresh)
    async with asyncio.timeout(15), asyncio.TaskGroup() as tasks:
        a = tasks.create_task(first(factory, access_key, cookie))
        await held.wait()
        b = tasks.create_task(second(factory, access_key, cookie))
        await _wait_for_locks(factory, 1)
        assert await _chain(factory, family) == before and not await _logout_logs(factory)
        release.set()
    rotation, exit_task = (a, b) if refresh_first else (b, a)
    assert exit_task.result() is None
    assert await _chain(factory, separate) == untouched
    assert (await _state(factory, "other"))[0].auth_version == 1
    rows = await _chain(factory, family)
    if refresh_first:
        signed = rotation.result()
        assert isinstance(signed, Refreshed)
        assert [row.revoked_reason for row in rows] == ["rotated", "reuse_detected"]
        assert rows[0].replaced_by_id == rows[1].id and rows[1].parent_id == rows[0].id
        assert await _refresh(factory, access_key, signed.refresh_token) is Rejected.REVOKED
        assert len(await _replays(factory)) == 1
        assert await _logout_logs(factory) == [_logged("REPLAY_HANDLED", OTHER)]
        alert.assert_awaited_once_with("refresh_replay")
    else:
        assert rotation.result() is Rejected.REVOKED
        assert [row.revoked_reason for row in rows] == ["logout"]
        assert await _replays(factory) == []
        assert await _logout_logs(factory) == [_logged("CURRENT_REVOKED", OTHER, OTHER, "other")]
        alert.assert_not_awaited()


@pytest.mark.parametrize("stage", ["write", "audit", "replay_audit", "second_audit", "commit"])
async def test_logout_atomic_failures(factory, access_key, monkeypatch, stage):
    cookie, family = await _ordinary(factory, access_key)
    if stage in ("replay_audit", "second_audit", "commit"):
        assert isinstance(await _refresh(factory, access_key, cookie), Refreshed)
    before = await _chain(factory, family)
    alert = AsyncMock()
    monkeypatch.setattr(logout, "alert", alert)

    visible = []

    async def fail(session, *args, **kwargs):
        if stage == "second_audit":
            inside = await session.scalar(
                text("""
                SELECT count(*) FROM audit_logs WHERE action='auth.refresh_replay'
            """)
            )
            visible.append((inside, len(await _replays(factory))))
        await session.execute(text("SELECT 1/0"))

    def lost_ack(session):
        raise SQLAlchemyError("private-marker")

    failure = AsyncMock(side_effect=fail)
    if stage == "commit":
        event.listen(Session, "after_commit", lost_ack)
    elif stage == "write":
        monkeypatch.setattr(logout, "revoke_current", failure)
    else:
        method = "insert_refresh_failure" if stage == "replay_audit" else "insert_logout"
        monkeypatch.setattr(audit, method, failure)
    try:
        with pytest.raises(logout.LogoutError, match="^DEPENDENCY_UNAVAILABLE$"):
            await _logout(factory, access_key, cookie)
    finally:
        if stage == "commit":
            event.remove(Session, "after_commit", lost_ack)
    alert.assert_awaited_once_with("logout_unavailable")
    if stage == "commit":
        assert [r.revoked_reason for r in await _chain(factory, family)] == [
            "rotated",
            "reuse_detected",
        ]
        assert len(await _replays(factory)) == 1
        assert await _logout_logs(factory) == [_logged("REPLAY_HANDLED", OTHER)]
    else:
        failure.assert_awaited_once()
        if stage == "second_audit":
            assert visible == [(1, 0)]
        assert await _chain(factory, family) == before
        assert await _replays(factory) == []
        expected = (
            [_logged("DEPENDENCY_UNAVAILABLE", OTHER, result="failure")] if stage == "write" else []
        )
        assert await _logout_logs(factory) == expected


async def test_logout_bearer_key_outage_records_anonymous_failure(factory, access_key):
    signed = await login.login_with_access(factory, "other", RIGHT, secret=access_key)
    before = (await _state(factory, "other"))[2]
    # 签验配置故障时业务事务尚未启动，审计库仍可用。
    short_key = SecretBytes(secrets.token_bytes(16))
    with pytest.raises(logout.LogoutError, match="^DEPENDENCY_UNAVAILABLE$"):
        await _logout(factory, short_key, bearer=signed.access_token)
    assert (await _state(factory, "other"))[2] == before
    logs = await _logout_logs(factory)
    assert logs == [_logged("DEPENDENCY_UNAVAILABLE", result="failure")]


async def test_concurrent_logouts(factory, access_key):
    cookie, family = await _ordinary(factory, access_key)
    async with asyncio.TaskGroup() as tasks, factory.begin() as blocker:
        await blocker.execute(text("SELECT id FROM users WHERE username='other' FOR UPDATE"))
        attempts = [tasks.create_task(_logout(factory, access_key, cookie)) for _ in range(2)]
        await _wait_for_locks(factory, 2)
        assert await _logout_logs(factory) == []
    assert all(task.result() is None for task in attempts)
    (row,) = await _chain(factory, family)
    assert row.revoked_reason == "logout" and row.revoked_at is not None
    # 请求开始时间并不保证锁的获取顺序。两次退出都留痕，但只能撤销一次。
    records = await _logout_logs(factory)
    assert len(records) == 2
    assert _logged("CURRENT_REVOKED", OTHER, OTHER, "other") in records
    assert _logged("NO_CHANGE", OTHER) in records
    assert await _replays(factory) == []


def _new_password():
    # 随机部分本身并不保证涵盖三类字符。
    return SecretStr("Aa7!" + secrets.token_urlsafe(24))


async def _change(factory, key, token, new, old=RIGHT):
    return await password_change.change_password(
        factory, token=token, secret=key, old_password=old, new_password=new
    )


async def _credentials(factory, uid=OTHER):
    async with factory.begin() as check:
        row = (
            await check.execute(
                text("""
            SELECT password_hash,must_change_password,auth_version,failed_login_count,
                   last_login_at,status FROM users WHERE id=:uid
        """),
                {"uid": uid},
            )
        ).one()
    # 断言失败也不能将哈希放进 pytest 输出。
    return (SecretStr(row.password_hash), *row[1:])


async def _changes(factory):
    async with factory.begin() as check:
        return (
            await check.execute(
                text("""
            SELECT resource_id,actor_id,actor_username,result,detail,resource_type,tenant_id
            FROM audit_logs WHERE action='auth.change_password' ORDER BY created_at
        """)
            )
        ).all()


def _change_log(reason, uid=OTHER, actor="other"):
    return (
        uid,
        uid if actor is not None else None,
        actor,
        "success" if reason == "PASSWORD_CHANGED" else "failure",
        {"reason": reason},
        "user",
        None,
    )


async def _expect_invalid_access(factory, key, token):
    with pytest.raises(AccessError, match="^AUTH_TOKEN_REVOKED$"):
        await authenticate(factory, token, key, Action.ME)


@pytest.mark.parametrize("name,uid", [("lin", LIN), ("other", OTHER)])
async def test_personal_change_all_sessions(factory, access_key, name, uid):
    signed = await login.login_with_access(factory, name, RIGHT, secret=access_key)
    if uid == OTHER:
        # 先形成轮转历史，再创建另一登录族。两台设备都有有效凭证。
        rotated = await _refresh(factory, access_key, signed.refresh_token)
        second, family = await _ordinary(factory, access_key)
    async with factory.begin() as prep:
        await prep.execute(
            text("UPDATE users SET failed_login_count=4 WHERE id=:uid"), {"uid": uid}
        )
    before = await _credentials(factory, uid)
    assert before[1] is (uid == LIN)
    original = (await _state(factory))[2]
    new = _new_password()
    assert await _change(factory, access_key, signed.access_token, new) is None
    after = await _credentials(factory, uid)
    assert after[0] != before[0] and after[1:] == (False, 2, 4, before[4], "active")
    # 独立验证参数与实际密码，同时检查原文未直接落库。
    hasher = PasswordHasher.from_parameters(RFC_9106_LOW_MEMORY)
    assert not hasher.check_needs_rehash(after[0].get_secret_value())
    verified = await asyncio.to_thread(
        hasher.verify, after[0].get_secret_value(), new.get_secret_value()
    )
    assert verified
    assert await _changes(factory) == [_change_log("PASSWORD_CHANGED", uid, name)]
    remaining = (await _state(factory))[2]
    preserved = Counter({k: v for k, v in original.items() if k[0] != uid or k[1] is not None})
    changed = [k for k in remaining if k[0] == uid and k[2] == "password_change"]
    assert len(changed) == 1 and changed[0][1] is not None
    preserved[changed[0]] = original[uid, None, None]
    assert remaining == preserved
    await _expect_invalid_access(factory, access_key, signed.access_token)
    # 即使用正确的新密码再次提交，旧令牌也不能再改一次。
    with pytest.raises(password_change.PasswordChangeError, match="^AUTH_TOKEN_REVOKED$"):
        await _change(factory, access_key, signed.access_token, _new_password(), new)
    assert await _credentials(factory, uid) == after
    assert (await _state(factory))[2] == remaining
    assert await _changes(factory) == [
        _change_log("PASSWORD_CHANGED", uid, name),
        _change_log("AUTH_TOKEN_REVOKED", None, None),
    ]
    if uid == OTHER:
        await _expect_invalid_access(factory, access_key, rotated.access_token)
        for refresh_token in (rotated.refresh_token, second):
            assert await _refresh(factory, access_key, refresh_token) is Rejected.REVOKED
        assert (await _chain(factory, family))[0].revoked_reason == "password_change"
    # 先用新口令成功登录，避免初值为 4 时用旧口令误触发锁定。
    again = await login.login_with_access(factory, name, new, secret=access_key)
    assert again.must_change_password is False and again.refresh_token is not None
    assert await authenticate(factory, again.access_token, access_key, Action.BUSINESS) == Identity(
        uid, 2, False
    )
    assert await login.login(factory, name, RIGHT) is INVALID


async def test_personal_change_rejections(factory, access_key):
    signed = await login.login_with_access(factory, "lin", RIGHT, secret=access_key)
    async with factory.begin() as prep:
        await prep.execute(text("UPDATE users SET failed_login_count=4 WHERE id=:id"), {"id": LIN})
    before = await _credentials(factory, LIN)
    original = (await _state(factory))[2]
    logs = []
    for old, new, code in (
        (WRONG, _new_password(), "AUTH_INVALID_CREDENTIALS"),
        (RIGHT, RIGHT, "VALIDATION_ERROR"),
        (SecretStr(chr(0xD800)), _new_password(), "VALIDATION_ERROR"),
        (None, _new_password(), "VALIDATION_ERROR"),
        (RIGHT, None, "VALIDATION_ERROR"),
        (RIGHT, SecretStr("short"), "VALIDATION_ERROR"),
    ):
        with pytest.raises(password_change.PasswordChangeError, match=f"^{code}$"):
            await _change(factory, access_key, signed.access_token, new, old)
        logs.append(_change_log(code, LIN, "lin"))
        assert await _credentials(factory, LIN) == before
        assert (await _state(factory))[2] == original and await _changes(factory) == logs
    for token, code in ((None, "AUTH_REQUIRED"), (SecretStr("invalid"), "AUTH_TOKEN_REVOKED")):
        with pytest.raises(password_change.PasswordChangeError, match=f"^{code}$"):
            await _change(factory, access_key, token, _new_password())
        logs.append(_change_log(code, None, None))
    assert await _changes(factory) == logs
    assert await _credentials(factory, LIN) == before


async def test_personal_change_concurrent(factory, access_key):
    signed = await login.login_with_access(factory, "other", RIGHT, secret=access_key)
    choices = [_new_password(), _new_password()]

    async def attempt(index):
        try:
            await _change(factory, access_key, signed.access_token, choices[index])
        except password_change.PasswordChangeError as exc:
            return str(exc)
        return None

    async with asyncio.timeout(20), asyncio.TaskGroup() as tasks, factory.begin() as blocker:
        await blocker.execute(text("SELECT id FROM users WHERE username='other' FOR UPDATE"))
        calls = [tasks.create_task(attempt(i)) for i in range(2)]
        await _wait_for_locks(factory, 2)
        assert not await _changes(factory)
    results = [task.result() for task in calls]
    assert results.count(None) == 1 and results.count("AUTH_TOKEN_REVOKED") == 1
    logs = await _changes(factory)
    assert len(logs) == 2 and _change_log("PASSWORD_CHANGED") in logs
    assert _change_log("AUTH_TOKEN_REVOKED", OTHER, None) in logs
    assert (await _credentials(factory))[2] == 2
    for value, result in zip(choices, results, strict=True):
        logged = await login.login(factory, "other", value)
        assert logged == (Verified(OTHER, 2, False) if result is None else INVALID)


@pytest.mark.parametrize("refresh_first", [True, False])
async def test_personal_change_vs_refresh(factory, access_key, monkeypatch, refresh_first):
    signed = await login.login_with_access(factory, "other", RIGHT, secret=access_key)
    family = await _initial_record(factory, signed.refresh_token)
    before = await _chain(factory, family)
    module, name = (
        (refresh, "mark_rotated") if refresh_first else (password_change.store, "revoke_all")
    )
    write = getattr(module, name)
    held, release = asyncio.Event(), asyncio.Event()

    async def pause(*args, **kwargs):
        await write(*args, **kwargs)
        held.set()
        await release.wait()

    monkeypatch.setattr(module, name, pause)
    async with asyncio.timeout(20), asyncio.TaskGroup() as tasks:

        def renew():
            return tasks.create_task(_refresh(factory, access_key, signed.refresh_token))

        def change():
            return tasks.create_task(
                _change(factory, access_key, signed.access_token, _new_password())
            )

        first = renew() if refresh_first else change()
        await held.wait()
        second = change() if refresh_first else renew()
        await _wait_for_locks(factory, 1)
        assert await _chain(factory, family) == before and (await _credentials(factory))[2] == 1
        assert await _changes(factory) == []
        release.set()

    renewal, changed = (first, second) if refresh_first else (second, first)
    assert changed.result() is None and (await _credentials(factory))[2] == 2
    await _expect_invalid_access(factory, access_key, signed.access_token)
    chain = await _chain(factory, family)
    if refresh_first:
        result = renewal.result()
        assert isinstance(result, Refreshed)
        assert [row.revoked_reason for row in chain] == ["rotated", "password_change"]
        assert chain[0].replaced_by_id == chain[1].id and chain[1].parent_id == chain[0].id
        await _expect_invalid_access(factory, access_key, result.access_token)
        assert await _refresh(factory, access_key, result.refresh_token) is Rejected.REVOKED
        assert await _refresh(factory, access_key, signed.refresh_token) is Rejected.REUSED
        assert len(await _replays(factory)) == 1 and await _chain(factory, family) == chain
    else:
        assert renewal.result() is Rejected.REVOKED
        assert [row.revoked_reason for row in chain] == ["password_change"]
    assert await _changes(factory) == [_change_log("PASSWORD_CHANGED")]


@pytest.mark.parametrize("stage", ["revoke", "audit", "commit", "hash", "key"])
async def test_personal_change_failure_boundaries(factory, access_key, monkeypatch, stage):
    signed = await login.login_with_access(factory, "lin", RIGHT, secret=access_key)
    before = await _credentials(factory, LIN)
    tokens = (await _state(factory))[2]
    new = _new_password()

    async def fail(session, *args, **kwargs):
        await session.execute(text("SELECT 1/0"))

    def lost_ack(session):
        raise SQLAlchemyError("private-marker")

    failure = AsyncMock(side_effect=fail)
    key = access_key
    if stage == "audit":
        monkeypatch.setattr(audit, "insert_password_change", failure)
    elif stage == "revoke":
        monkeypatch.setattr(password_change.store, "revoke_all", failure)
    elif stage == "commit":
        event.listen(Session, "after_commit", lost_ack)
    elif stage == "hash":
        async with factory.begin() as prep:
            await prep.execute(
                text("UPDATE users SET password_hash='invalid' WHERE id=:id"), {"id": LIN}
            )
        before = await _credentials(factory, LIN)
    elif stage == "key":
        key = SecretBytes(secrets.token_bytes(16))

    try:
        with pytest.raises(password_change.PasswordChangeError, match="^DEPENDENCY_UNAVAILABLE$"):
            await _change(factory, key, signed.access_token, new)
    finally:
        if stage == "commit":
            event.remove(Session, "after_commit", lost_ack)
    if stage in ("audit", "revoke"):
        failure.assert_awaited_once()
    after = await _credentials(factory, LIN)
    logs = await _changes(factory)
    if stage == "commit":
        assert after[0] != before[0] and after[1:3] == (False, 2)
        assert (await _state(factory))[2][LIN, None, None] == 0
        assert logs == [_change_log("PASSWORD_CHANGED", LIN, "lin")]
        assert await login.login(factory, "lin", new) == Verified(LIN, 2, False)
    else:
        assert before == after and (await _state(factory))[2] == tokens
        target = None if stage == "key" else LIN
        expected = [] if stage == "audit" else [_change_log("DEPENDENCY_UNAVAILABLE", target, None)]
        assert logs == expected


async def test_personal_change_rechecks_hash_while_waiting(factory, access_key):
    signed = await login.login_with_access(factory, "other", RIGHT, secret=access_key)
    # 故意只变哈希，不改版本，捕获仅比较版本的错误实现。
    async with asyncio.TaskGroup() as tasks, factory.begin() as blocker:
        await blocker.execute(
            text("UPDATE users SET password_hash='changed' WHERE id=:id"), {"id": OTHER}
        )

        async def attempt():
            with pytest.raises(password_change.PasswordChangeError, match="^AUTH_TOKEN_REVOKED$"):
                await _change(factory, access_key, signed.access_token, _new_password())

        tasks.create_task(attempt())
        await _wait_for_locks(factory, 1)
    state = await _credentials(factory)
    assert state[0] == SecretStr("changed") and state[2] == 1
    assert await _changes(factory) == [_change_log("AUTH_TOKEN_REVOKED", OTHER, None)]
    await _initial_record(factory, signed.refresh_token)


def _browser_request(token, csrf_value, *, origin="https://console.example", header=True):
    cookies = "csrf_token=" + csrf_value.get_secret_value()
    if token is not None:
        cookies += "; refresh_token=" + token.get_secret_value()
    headers = [(b"cookie", cookies.encode()), (b"origin", origin.encode())]
    if header:
        headers.append((b"x-csrf-token", csrf_value.get_secret_value().encode()))
    return Request({"type": "http", "method": "POST", "headers": headers})


async def test_csrf_rotation_boundary(factory, access_key):
    settings = Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://qa@localhost/test",
        allowed_origins="https://console.example",
    )
    args = dict(secret=access_key, peer_ip=PEER, user_agent=None)
    signed = await login.login_with_access(factory, "other", RIGHT, secret=access_key)
    original = signed.refresh_token
    family = await _initial_record(factory, original)
    csrf_value = csrf_api.issue_csrf_token()
    # 合法双提交先完成一次真实轮转，留下可观察的后继。
    valid = _browser_request(original, csrf_value)
    result = await csrf_api.refresh_request(valid, settings, factory, **args)
    assert isinstance(result, Refreshed)
    chain = await _chain(factory, family)
    assert [row.revoked_reason for row in chain] == ["rotated", None]
    before = await _state(factory, "other")
    for index, bad in enumerate(
        (
            _browser_request(original, csrf_value, origin="https://other.example"),
            _browser_request(original, csrf_value, header=False),
        ),
        1,
    ):
        with pytest.raises(csrf_api.CsrfError, match="^CSRF_TOKEN_INVALID$"):
            await csrf_api.refresh_request(bad, settings, factory, **args)
        assert await _logout_logs(factory) == [_logged("CSRF_TOKEN_INVALID", result="failure")] * (
            index - 1
        )
        with pytest.raises(logout.LogoutError, match="^CSRF_TOKEN_INVALID$"):
            await csrf_api.logout_request(
                bad, settings, factory, bearer=signed.access_token, **args
            )
        assert await _chain(factory, family) == chain and await _replays(factory) == []
        after = await _state(factory, "other")
        assert after[::2] == before[::2] and len(after[1]) == len(before[1]) + index
        assert (
            await _logout_logs(factory) == [_logged("CSRF_TOKEN_INVALID", result="failure")] * index
        )

    # 同一份历史凭证通过校验后必须进入严格重放处置，不能因为前面的拒绝被放宽。
    assert await csrf_api.refresh_request(valid, settings, factory, **args) is Rejected.REUSED
    assert [row.revoked_reason for row in await _chain(factory, family)] == [
        "rotated",
        "reuse_detected",
    ]
    assert len(await _replays(factory)) == 1
    assert await _refresh(factory, access_key, result.refresh_token) is Rejected.REVOKED


async def test_csrf_logout_cookie_precedence(factory, access_key):
    settings = Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://qa@localhost/test",
        allowed_origins="https://console.example",
    )
    restricted = await login.login_with_access(factory, "lin", RIGHT, secret=access_key)
    args = dict(secret=access_key, peer_ip=PEER, user_agent=None, bearer=restricted.access_token)
    token, family = await _ordinary(factory, access_key)
    before = await _chain(factory, family)
    value = csrf_api.issue_csrf_token()
    # 仅带 csrf_token 不属于携带刷新凭证，受限 Bearer 仍可退出。
    bare = _browser_request(None, value, origin="null", header=False)
    await csrf_api.logout_request(bare, settings, factory, **args)
    empty = _browser_request(SecretStr(""), value, header=False)
    duplicate = _browser_request(token, value)
    duplicate.scope["headers"].append((b"cookie", b"refresh_token="))
    merged = _browser_request(None, value)
    merged.scope["headers"].append((b"cookie", b"other=a, refresh_token="))
    for bad in (empty, duplicate, merged):
        with pytest.raises(logout.LogoutError, match="^CSRF_TOKEN_INVALID$"):
            await csrf_api.logout_request(bad, settings, factory, **args)
        assert await _chain(factory, family) == before
    await csrf_api.logout_request(_browser_request(token, value), settings, factory, **args)
    assert (await _chain(factory, family))[0].revoked_reason == "logout"
    assert await _logout_logs(factory) == [
        _logged("BEARER_ONLY", LIN, LIN, "lin"),
        _logged("CSRF_TOKEN_INVALID", result="failure"),
        _logged("CSRF_TOKEN_INVALID", result="failure"),
        _logged("CSRF_TOKEN_INVALID", result="failure"),
        _logged("CURRENT_REVOKED", OTHER, OTHER, "other"),
    ]


async def test_csrf_denial_requires_logout_audit(factory, access_key, monkeypatch):
    settings = Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://qa@localhost/test",
        allowed_origins="https://console.example",
    )
    token, family = await _ordinary(factory, access_key)
    before = await _chain(factory, family)
    bad = _browser_request(token, csrf_api.issue_csrf_token(), header=False)
    failure = AsyncMock(side_effect=SQLAlchemyError("audit failure"))
    monkeypatch.setattr(audit, "insert_logout", failure)
    with pytest.raises(logout.LogoutError, match="^DEPENDENCY_UNAVAILABLE$"):
        await csrf_api.logout_request(
            bad, settings, factory, bearer=None, secret=access_key, peer_ip=PEER, user_agent=None
        )
    failure.assert_awaited_once()
    assert await _chain(factory, family) == before
    assert await _logout_logs(factory) == [] and await _replays(factory) == []
