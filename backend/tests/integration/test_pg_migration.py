"""P1-01 模式 C。仅在一次性空库运行真实迁移，禁止传入已有数据库地址。"""

import asyncio
import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import asyncpg
import pytest
from sqlalchemy import URL
from sqlalchemy.dialects.postgresql import dialect

from app.models import Base, register_models
from tests.conftest import requires_integration
from tests.pg_identity import IdentityError
from tests.pg_migration import check_schema
from tests.pg_sandbox import _Allocation, _managed_postgres, _session

pytestmark = [pytest.mark.integration, requires_integration]


@pytest.fixture
def allocation(pg_bin: Path):
    with _managed_postgres(pg_bin, case="mode_c") as owner:
        assert not owner.sandbox.passwords
        yield owner
    assert owner.state == "released"
    assert not owner.record.parent.exists()


def _registered(owner: _Allocation) -> str:
    owner._check_record("created")
    db = owner.sandbox
    if (
        owner.created["case"] != "mode_c"
        or owner.created["port"] != db.port
        or owner.created["cluster"] != db.target.cluster_name
        or owner.created["target"] != db.target.model_dump()
        or not owner.migration_password
    ):
        raise IdentityError("migration_registration")
    return owner.migration_password


def _migrate(owner, expected, action, revision, *, error=None):
    secret = _registered(owner)
    db = owner.sandbox
    target = db.target.model_dump()
    if error == "database_ok":
        # 只改子进程预期 OID，连接仍指向本轮独占的库。
        target["database_oid"] += 1
    url = URL.create(
        "postgresql+asyncpg", "qa_migrate", secret, "127.0.0.1", db.port, db.target.database
    )
    keep = {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "PATH", "COMSPEC", "LANG"}
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[2])
    env["MIGRATION_DATABASE_URL"] = url.render_as_string(hide_password=False)
    request = dict(
        target=target,
        expected=expected,
        action=action,
        revision=revision,
        interrupt=error == "ddl_interrupted",
    )
    result = subprocess.run(
        [sys.executable, "-B", "-m", "tests.pg_migration"],
        input=json.dumps(request).encode(),
        env=env,
        capture_output=True,
        timeout=30,
    )
    # 不在断言中展开整个子进程结果，避免意外暴露连接串。
    if secret.encode() in result.stdout + result.stderr:
        pytest.fail("迁移输出包含凭证", pytrace=False)
    if error:
        assert result.returncode == 1
        assert result.stderr.strip().endswith(b"[migrate] online_migration_failed")
        assert result.stdout.strip() == error.encode()
    else:
        assert result.returncode == 0
        assert result.stdout.strip() == b"migrated"


async def _inspect(owner: _Allocation, expected: str, *, exercise_writes: bool = False):
    secret = await asyncio.to_thread(_registered, owner)
    db = owner.sandbox
    async with _session(
        db.port, db.target.database, "qa_migrate", {"qa_migrate": secret}, db.target.cluster_name
    ) as conn:
        await check_schema(conn, db.target, expected)
        if expected in {"0002", "0003", "0004", "0005", "0006", "0007"}:
            async with conn.transaction(readonly=True):
                await _columns(conn, expected)
            if not exercise_writes:
                return
            # 使用合成值验证约束，整组写入回滚，第二次升级仍从空表开始。
            transaction = conn.transaction()
            await transaction.start()
            try:
                await _writes(conn)
                if expected in {"0003", "0004", "0005", "0006", "0007"}:
                    await _dictionary_writes(conn)
                if expected in {"0004", "0005", "0006", "0007"}:
                    await _association_writes(conn)
                if expected in {"0005", "0006", "0007"}:
                    await _membership_writes(conn)
                if expected in {"0006", "0007"}:
                    await _refresh_writes(conn)
                if expected == "0007":
                    await _audit_writes(conn)
            finally:
                await transaction.rollback()


async def _columns(conn, expected):
    register_models()
    # 退回 0002 时字典表必须消失，不能让当前 ORM 反过来决定旧版应有哪些表。
    tables = ["users", "tenants"]
    if expected in {"0003", "0004", "0005", "0006", "0007"}:
        tables.extend(["roles", "permissions"])
    if expected in {"0004", "0005", "0006", "0007"}:
        tables.extend(["user_roles", "role_permissions"])
    if expected in {"0005", "0006", "0007"}:
        tables.append("tenant_members")
        # 部分唯一索引不在 pg_constraint 中。降级中断后也要复查谓词和索引有效性。
        index = await conn.fetchrow("""
            SELECT indisunique, indisvalid, indnkeyatts,
                   pg_get_indexdef(indexrelid, 1, true), pg_get_indexdef(indexrelid, 2, true),
                   pg_get_expr(indpred, indrelid)
            FROM pg_index WHERE indrelid='tenant_members'::regclass
                AND indexrelid='uq_tenant_members_active'::regclass
        """)
        assert index == (True, True, 2, "tenant_id", "user_id", "(removed_at IS NULL)")
    if expected in {"0006", "0007"}:
        tables.append("refresh_tokens")
        await _refresh_constraints(conn)
    if expected == "0007":
        tables.append("audit_logs")
        await _audit_constraints(conn)
    for name in tables:
        table = Base.metadata.tables[name]
        rows = await conn.fetch(
            """
            SELECT attname, format_type(atttypid, atttypmod), attnotnull
            FROM pg_attribute WHERE attrelid = $1::regclass AND attnum > 0 AND NOT attisdropped
        """,
            table.name,
        )
        assert {r[0]: (r[1], r[2]) for r in rows} == {
            c.name: (
                _catalog_type(c.type),
                not c.nullable,
            )
            for c in table.columns
        }
        names = await conn.fetch(
            "SELECT conname FROM pg_constraint WHERE conrelid = $1::regclass AND convalidated",
            table.name,
        )
        assert {row[0] for row in names} == {c.name for c in table.constraints}


def _catalog_type(column_type):
    # format_type 使用完整的 SQL 类型名。只替换前缀，保留长度并区分定长和变长。
    sql = column_type.compile(dialect=dialect()).lower()
    if sql.startswith("char("):
        return "character" + sql.removeprefix("char")
    return sql.replace("varchar", "character varying")


async def _refresh_constraints(conn):
    # 名字相同不代表引用方向、删除策略和索引条件正确。中断恢复后也要核对定义。
    keys = await conn.fetch("""
        SELECT conname, confmatchtype::text, confdeltype::text, pg_get_constraintdef(oid)
        FROM pg_constraint WHERE conrelid='refresh_tokens'::regclass
            AND confrelid=conrelid AND contype='f' AND convalidated
    """)
    assert {tuple(key) for key in keys} == {
        (
            f"fk_refresh_tokens_{pointer}",
            "s",
            "a",
            f"FOREIGN KEY ({pointer}, user_id, family_id) "
            "REFERENCES refresh_tokens(id, user_id, family_id)",
        )
        for pointer in ("parent_id", "replaced_by_id")
    }
    indexes = await conn.fetch("""
        SELECT indexrelid::regclass::text, indisunique,
               ARRAY(SELECT pg_get_indexdef(indexrelid, n, true)
                     FROM generate_series(1, indnkeyatts) AS n ORDER BY n),
               pg_get_expr(indpred, indrelid)
        FROM pg_index WHERE indrelid='refresh_tokens'::regclass AND indisvalid
    """)
    assert {name: (unique, columns, predicate) for name, unique, columns, predicate in indexes} == {
        "pk_refresh_tokens": (True, ["id"], None),
        "uq_refresh_tokens_token_hash": (True, ["token_hash"], None),
        "uq_refresh_tokens_id_user_id_family_id": (True, ["id", "user_id", "family_id"], None),
        "idx_refresh_tokens_family": (False, ["family_id"], None),
        "idx_refresh_tokens_user_active": (
            False,
            ["user_id", "expires_at"],
            "(revoked_at IS NULL)",
        ),
        "idx_refresh_tokens_expiry": (False, ["expires_at", "family_id"], None),
    }


async def _writes(conn):
    user = await conn.fetchrow("""
        INSERT INTO users(username, password_hash) VALUES ('learner', 'fixture')
        RETURNING id, created_at, updated_at, status, failed_login_count, locked_at,
                  must_change_password, auth_version, is_platform_admin
    """)
    tenant = await conn.fetchrow("""
        INSERT INTO tenants(code, name) VALUES ('lab', 'Lab') RETURNING id, created_at,
            updated_at, status, timezone
    """)
    for row in (user, tenant):
        assert isinstance(row["id"], UUID)
        assert row["created_at"] == row["updated_at"]
        assert row["created_at"].tzinfo == UTC
    assert tuple(user)[3:] == ("active", 0, None, True, 1, False)
    assert tuple(tenant)[3:] == ("active", "Asia/Shanghai")
    await conn.execute("""
        INSERT INTO users(username, password_hash) VALUES ('second', 'fixture');
        UPDATE users SET email='a@example.invalid', failed_login_count=4 WHERE username='learner';
    """)
    for sql, constraint in [
        ("UPDATE users SET username='learner' WHERE username='second'", "uq_users_username"),
        ("UPDATE users SET email='a@example.invalid' WHERE username='second'", "uq_users_email"),
        ("INSERT INTO tenants(code,name) VALUES ('lab','Other')", "uq_tenants_code"),
        ("UPDATE tenants SET status='locked'", "ck_tenants_status"),
        ("UPDATE users SET status='archived'", "ck_users_status"),
        ("UPDATE users SET auth_version=0", "ck_users_auth_version"),
        ("UPDATE users SET failed_login_count=-1", "ck_users_failed_login_count"),
        ("UPDATE users SET failed_login_count=5 WHERE username='learner'", "ck_users_lock_state"),
        ("UPDATE users SET locked_at=now()", "ck_users_lock_state"),
        ("UPDATE users SET status='locked', failed_login_count=5", "ck_users_lock_state"),
        (
            "UPDATE users SET status='locked', locked_at=now() WHERE username='learner'",
            "ck_users_lock_state",
        ),
    ]:
        # 每个反例用独立保存点，失败后恢复现场，不能把上一次错误算作本次拒绝。
        with pytest.raises(asyncpg.IntegrityConstraintViolationError) as caught:
            async with conn.transaction():
                await conn.execute(sql)
        assert caught.value.constraint_name == constraint
        assert caught.value.sqlstate == ("23505" if constraint.startswith("uq_") else "23514")
    assert await conn.fetchrow("""
        SELECT status, failed_login_count, locked_at FROM users WHERE username='learner'
    """) == ("active", 4, None)
    locked = await conn.fetchrow("""
        UPDATE users SET status='locked', failed_login_count=5,
            locked_at='2026-12-28 16:00:00+08' WHERE username='learner'
        RETURNING status, failed_login_count, locked_at
    """)
    assert locked == ("locked", 5, datetime(2026, 12, 28, 8, tzinfo=UTC))
    await conn.execute("""
        UPDATE users SET status='disabled', failed_login_count=0, locked_at=NULL;
        UPDATE tenants SET status='disabled';
        UPDATE tenants SET status='archived';
    """)


async def _dictionary_writes(conn):
    # 0003 只建表。下面的记录仅用于测试，随外层事务一起回滚。
    assert await conn.fetchval("SELECT count(*) FROM roles") == 0
    assert await conn.fetchval("SELECT count(*) FROM permissions") == 0
    role = await conn.fetchrow("""
        INSERT INTO roles(code, name) VALUES ('customer_viewer', 'Viewer')
        RETURNING id, scope, is_system
    """)
    assert isinstance(role["id"], UUID)
    assert tuple(role)[1:] == ("tenant", False)
    await conn.execute("""
        INSERT INTO roles(code, name, scope, is_system)
        VALUES ('platform_admin', 'Platform Admin', 'platform', true)
    """)
    for code, scope, constraint in [
        ("customer_viewer", "platform", "uq_roles_code"),
        ("operations_engineer", "global", "ck_roles_scope"),
    ]:
        with pytest.raises(asyncpg.IntegrityConstraintViolationError) as caught:
            async with conn.transaction():
                await conn.execute(
                    "INSERT INTO roles(code, name, scope) VALUES ($1, 'Example', $2)", code, scope
                )
        assert caught.value.constraint_name == constraint
        assert caught.value.sqlstate == ("23505" if constraint == "uq_roles_code" else "23514")

    insert = """
        INSERT INTO permissions(code, resource, action) VALUES ($1, $2, $3) RETURNING id
    """
    # 同一资源可以有不同动作，不同资源也可以共用 read。
    for values in [
        ("event:read", "event", "read"),
        ("event:read:all", "event", "read_all"),
        ("device:read", "device", "read"),
    ]:
        assert isinstance(await conn.fetchval(insert, *values), UUID)

    # 反例每次只撞一条唯一约束，防止误把编码重复当作组合唯一生效。
    for values, constraint in [
        (("event:read", "device", "write"), "uq_permissions_code"),
        (("event:view", "event", "read"), "uq_permissions_resource_action"),
    ]:
        with pytest.raises(asyncpg.UniqueViolationError) as caught:
            async with conn.transaction():
                await conn.fetchval(insert, *values)
        assert caught.value.constraint_name == constraint
        assert caught.value.sqlstate == "23505"
    assert await conn.fetchval("SELECT count(*) FROM permissions") == 3


async def _association_writes(conn):
    # 只用本次事务的合成账号和刚写入的字典。这里没有调用平台授权接口。
    assert await conn.fetchval("SELECT count(*) FROM user_roles") == 0
    assert await conn.fetchval("SELECT count(*) FROM role_permissions") == 0
    users = await conn.fetch("""
        INSERT INTO users(username, password_hash, is_platform_admin)
        VALUES ('admin_a', 'fixture', true), ('admin_b', 'fixture', true) RETURNING id
    """)
    admin = await conn.fetchval("SELECT id FROM roles WHERE code='platform_admin'")
    viewer = await conn.fetchval("SELECT id FROM roles WHERE code='customer_viewer'")
    event = await conn.fetchval("SELECT id FROM permissions WHERE code='event:read'")
    device = await conn.fetchval("SELECT id FROM permissions WHERE code='device:read'")
    assign = "INSERT INTO user_roles(user_id, role_id) VALUES ($1, $2)"
    grant = "INSERT INTO role_permissions(role_id, permission_id) VALUES ($1, $2)"
    await conn.executemany(assign, [(row["id"], admin) for row in users])
    # 平台管理员有两项权限，客户查看者只共享查看设备的权限。
    await conn.executemany(grant, [(admin, event), (admin, device), (viewer, device)])

    missing = UUID(int=0)
    user = users[0]["id"]
    for sql, left, right, constraint in [
        (assign, user, admin, "pk_user_roles"),
        (grant, viewer, device, "pk_role_permissions"),
        (assign, missing, admin, "fk_user_roles_user_id"),
        (assign, user, missing, "fk_user_roles_role_id"),
        (grant, missing, event, "fk_role_permissions_role_id"),
        (grant, viewer, missing, "fk_role_permissions_permission_id"),
    ]:
        # 每个反例只破坏一项约束。回滚到保存点后再检查下一对编号。
        with pytest.raises(asyncpg.IntegrityConstraintViolationError) as caught:
            async with conn.transaction():
                await conn.execute(sql, left, right)
        assert caught.value.constraint_name == constraint
        assert caught.value.sqlstate == ("23505" if constraint.startswith("pk_") else "23503")

    # 仍被引用的权限不得被静默级联删除。
    with pytest.raises(asyncpg.ForeignKeyViolationError) as caught:
        async with conn.transaction():
            await conn.execute("DELETE FROM permissions WHERE id=$1", device)
    assert caught.value.constraint_name == "fk_role_permissions_permission_id"
    assert await conn.fetchval("SELECT count(*) FROM user_roles") == 2
    rows = await conn.fetch("""
        SELECT r.code, p.code FROM role_permissions rp
        JOIN roles r ON r.id=rp.role_id JOIN permissions p ON p.id=rp.permission_id
    """)
    assert {tuple(row) for row in rows} == {
        ("platform_admin", "event:read"),
        ("platform_admin", "device:read"),
        ("customer_viewer", "device:read"),
    }


async def _membership_writes(conn):
    # 另建有效账号与两个租户，避免使用前面生命周期测试已禁用的账号和归档的租户。
    assert await conn.fetchval("SELECT count(*) FROM tenant_members") == 0
    lin = await conn.fetchval("""
        INSERT INTO users(username, password_hash) VALUES ('lin', 'fixture') RETURNING id
    """)
    admin = await conn.fetchval("SELECT id FROM users WHERE username='admin_a'")
    first = await conn.fetchval("INSERT INTO tenants(code,name) VALUES ('a','A') RETURNING id")
    second = await conn.fetchval("INSERT INTO tenants(code,name) VALUES ('b','B') RETURNING id")
    viewer = await conn.fetchval("SELECT id FROM roles WHERE code='customer_viewer'")
    operator = await conn.fetchval("""
        INSERT INTO roles(code, name, scope, is_system)
        VALUES ('operations_engineer', 'Operations Engineer', 'tenant', true) RETURNING id
    """)
    join = """
        INSERT INTO tenant_members(tenant_id, user_id, role_id) VALUES ($1, $2, $3)
        RETURNING id, created_at, removed_at, removed_by
    """
    old = await conn.fetchrow(join, first, lin, operator)
    old_id, joined, removed_at, removed_by = old
    assert isinstance(old_id, UUID) and joined.tzinfo == UTC
    assert removed_at is None and removed_by is None
    other_id = await conn.fetchval(join, second, lin, viewer)
    await conn.execute(join, first, admin, viewer)

    # 换角色也不能绕过同一公司同一用户只允许一条有效记录的规则。
    with pytest.raises(asyncpg.UniqueViolationError) as duplicate:
        async with conn.transaction():
            await conn.execute(join, first, lin, viewer)
    assert duplicate.value.constraint_name == "uq_tenant_members_active"
    assert duplicate.value.sqlstate == "23505"

    remove = "UPDATE tenant_members SET removed_at=$1, removed_by=$2 WHERE id=$3"
    for at, by, check in [
        (joined, None, "ck_tenant_members_removal_pair"),
        (None, admin, "ck_tenant_members_removal_pair"),
        (joined - timedelta(microseconds=1), admin, "ck_tenant_members_removal_time"),
    ]:
        with pytest.raises(asyncpg.CheckViolationError) as invalid:
            async with conn.transaction():
                await conn.execute(remove, at, by, old_id)
        assert invalid.value.constraint_name == check

    missing = UUID(int=0)
    for sql, args, column in [
        (join, (missing, lin, viewer), "tenant_id"),
        (join, (second, missing, viewer), "user_id"),
        (join, (second, admin, missing), "role_id"),
        (remove, (joined, missing, old_id), "removed_by"),
    ]:
        with pytest.raises(asyncpg.ForeignKeyViolationError) as orphan:
            async with conn.transaction():
                await conn.execute(sql, *args)
        assert orphan.value.constraint_name == f"fk_tenant_members_{column}"

    # 恰好等于加入时刻允许移除。重加显式选新角色，原身份和另一租户都须保留。
    assert await conn.execute(remove, joined, admin, old_id) == "UPDATE 1"
    new_id = await conn.fetchval(join, first, lin, viewer)
    assert new_id != old_id
    rows = await conn.fetch(
        """
        SELECT id, tenant_id, role_id, removed_at, removed_by
        FROM tenant_members WHERE user_id=$1
    """,
        lin,
    )
    assert {tuple(row) for row in rows} == {
        (old_id, first, operator, joined, admin),
        (new_id, first, viewer, None, None),
        (other_id, second, viewer, None, None),
    }


@pytest.mark.parametrize("target", ["0002", "0003", "0004", "0005", "0006", "head"])
def test_round_trip(allocation, target):
    expected = "empty"
    top = "0007" if target == "head" else target
    # 各版独立从空库开始，逐级回退时检查该版本保留的表和约束。
    steps = [("upgrade", target, top)]
    if top == "0007":
        steps.append(("downgrade", "0006", "0006"))
    if top in {"0006", "0007"}:
        steps.append(("downgrade", "0005", "0005"))
    if top in {"0005", "0006", "0007"}:
        steps.append(("downgrade", "0004", "0004"))
    if top in {"0004", "0005", "0006", "0007"}:
        steps.append(("downgrade", "0003", "0003"))
    if top in {"0003", "0004", "0005", "0006", "0007"}:
        steps.append(("downgrade", "0002", "0002"))
    for action, revision, after in [
        *steps,
        ("downgrade", "0001", "0001"),
        ("downgrade", "base", "base"),
        ("upgrade", target, top),
    ]:
        _migrate(allocation, expected, action, revision)
        asyncio.run(_inspect(allocation, after, exercise_writes=True))
        expected = after


@pytest.mark.parametrize("error", ["database_ok", "unexpected_objects", "ddl_interrupted"])
def test_upgrade_stops_without_partial_tables(allocation, error):
    expected = "0001" if error == "unexpected_objects" else "empty"
    _migrate(allocation, expected, "upgrade", "head", error=error)
    asyncio.run(_inspect(allocation, "empty"))


def test_interrupted_downgrade_restores_both_tables(allocation):
    _migrate(allocation, "empty", "upgrade", "0002")
    _migrate(allocation, "0002", "downgrade", "0001", error="ddl_interrupted")
    asyncio.run(_inspect(allocation, "0002"))


@pytest.mark.parametrize(
    ("before", "action", "target"), [("0002", "upgrade", "0003"), ("0003", "downgrade", "0002")]
)
def test_dictionary_ddl_rolls_back(allocation, before, action, target):
    _migrate(allocation, "empty", "upgrade", before)
    _migrate(allocation, before, action, target, error="ddl_interrupted")
    asyncio.run(_inspect(allocation, before))


@pytest.mark.parametrize(
    ("before", "action", "target"), [("0003", "upgrade", "0004"), ("0004", "downgrade", "0003")]
)
def test_association_ddl_rolls_back(allocation, before, action, target):
    _migrate(allocation, "empty", "upgrade", before)
    _migrate(allocation, before, action, target, error="ddl_interrupted")
    asyncio.run(_inspect(allocation, before))


@pytest.mark.parametrize(
    ("before", "action", "target"), [("0004", "upgrade", "0005"), ("0005", "downgrade", "0004")]
)
def test_membership_ddl_rolls_back(allocation, before, action, target):
    _migrate(allocation, "empty", "upgrade", before)
    _migrate(allocation, before, action, target, error="ddl_interrupted")
    asyncio.run(_inspect(allocation, before))


@pytest.mark.parametrize(
    ("before", "action", "target"), [("0005", "upgrade", "0006"), ("0006", "downgrade", "0005")]
)
def test_refresh_ddl_rolls_back(allocation, before, action, target):
    _migrate(allocation, "empty", "upgrade", before)
    _migrate(allocation, before, action, target, error="ddl_interrupted")
    asyncio.run(_inspect(allocation, before))


def test_wrong_revision_stops_before_upgrade(allocation):
    _migrate(allocation, "empty", "upgrade", "0001")
    # 版本表存在时，base 与 0001 的对象名相同。必须再查版本行。
    _migrate(allocation, "base", "upgrade", "head", error="unexpected_revision")
    asyncio.run(_inspect(allocation, "0001"))


async def _refresh_writes(conn):
    # 只用合成摘要占位。直接写库验证约束，不在此模拟签发或凭证校验。
    assert await conn.fetchval("SELECT count(*) FROM refresh_tokens") == 0
    lin = await conn.fetchval("SELECT id FROM users WHERE username='lin'")
    other = await conn.fetchval("SELECT id FROM users WHERE username='admin_a'")
    desktop, phone = UUID(int=1), UUID(int=2)
    insert = """
        INSERT INTO refresh_tokens(user_id, family_id, token_hash, parent_id, expires_at)
        VALUES ($1, $2, $3, $4, now() + interval '7 days')
        RETURNING id, issued_at, created_at, expires_at,
                  parent_id, replaced_by_id, revoked_at, revoked_reason
    """
    head = await conn.fetchrow(insert, lin, desktop, "a" * 64, None)
    old = head["id"]
    assert isinstance(old, UUID) and head["issued_at"].tzinfo == UTC
    assert head["issued_at"] == head["created_at"] == head["expires_at"] - timedelta(days=7)
    assert tuple(head)[4:] == (None, None, None, None)
    mobile = await conn.fetchval(insert, lin, phone, "b" * 64, None)
    # 特意让另一用户使用相同的族编号，隔离验证 user_id 这一列的作用。
    foreign = await conn.fetchval(insert, other, desktop, "c" * 64, None)
    latest = await conn.fetchval(insert, lin, desktop, "d" * 64, old)
    assert (
        await conn.execute(
            """
        UPDATE refresh_tokens SET replaced_by_id=$1, revoked_at=now(), revoked_reason='rotated'
        WHERE id=$2
    """,
            latest,
            old,
        )
        == "UPDATE 1"
    )

    missing = UUID(int=0)
    reason_sql = "UPDATE refresh_tokens SET revoked_reason=$1, revoked_at=now() WHERE id=$2"
    for reason in (
        "logout",
        "password_change",
        "user_disabled",
        "account_locked",
        "reuse_detected",
        "admin_revoke",
    ):
        assert await conn.execute(reason_sql, reason, foreign) == "UPDATE 1"
    cases = [
        (insert, (other, phone, "a" * 64, None), "23505", "uq_refresh_tokens_token_hash"),
        (insert, (missing, phone, "e" * 64, None), "23503", "fk_refresh_tokens_user_id"),
        (reason_sql, ("unknown", latest), "23514", "ck_refresh_tokens_revoked_reason"),
    ]
    for pointer, source, referenced in [
        ("parent_id", latest, old),
        ("replaced_by_id", old, latest),
    ]:
        constraint = f"fk_refresh_tokens_{pointer}"
        # 列名仅取上方固定值。每次只改变目标，验证未知记录、跨登录和跨用户。
        for wrong in (missing, mobile, foreign):
            cases.append(
                (
                    f"UPDATE refresh_tokens SET {pointer}=$1 WHERE id=$2",
                    (wrong, source),
                    "23503",
                    constraint,
                )
            )
        cases.append(("DELETE FROM refresh_tokens WHERE id=$1", (referenced,), "23503", constraint))
    for sql, args, state, constraint in cases:
        with pytest.raises(asyncpg.IntegrityConstraintViolationError) as caught:
            async with conn.transaction():
                await conn.execute(sql, *args)
        assert (caught.value.sqlstate, caught.value.constraint_name) == (state, constraint)

    rows = await conn.fetch(
        """
        SELECT id, parent_id, replaced_by_id, revoked_reason FROM refresh_tokens
        WHERE user_id=$1 AND family_id=$2
    """,
        lin,
        desktop,
    )
    assert {tuple(row) for row in rows} == {
        (old, None, latest, "rotated"),
        (latest, old, None, None),
    }
    # 仅验证 NO ACTION 在语句结束时检查引用。这里没有实现保留期、授权或审计。
    assert (
        await conn.execute(
            "DELETE FROM refresh_tokens WHERE user_id=$1 AND family_id=$2", lin, desktop
        )
        == "DELETE 2"
    )
    assert {row["id"] for row in await conn.fetch("SELECT id FROM refresh_tokens")} == {
        mobile,
        foreign,
    }


async def _audit_constraints(conn):
    # 读取真实排序位。仅核对列名无法发现 created_at 的 DESC 丢失。
    rows = await conn.fetch("""
        SELECT indexrelid::regclass::text, indisunique,
               ARRAY(SELECT pg_get_indexdef(indexrelid, n, true)
                     FROM generate_series(1, indnkeyatts) AS n ORDER BY n),
               indoption::text, pg_get_expr(indpred, indrelid)
        FROM pg_index WHERE indrelid='audit_logs'::regclass AND indisvalid
    """)
    # B-tree 位标志 3 表示 DESC 且 NULLS FIRST，0 表示默认升序。
    assert {
        name: (unique, keys, options, where) for name, unique, keys, options, where in rows
    } == {
        "pk_audit_logs": (True, ["id"], "0", None),
        "idx_audit_logs_tenant_time": (False, ["tenant_id", "created_at"], "0 3", None),
        "idx_audit_logs_actor_time": (False, ["actor_id", "created_at"], "0 3", None),
        "idx_audit_logs_action_time": (False, ["action", "created_at"], "0 3", None),
        "idx_audit_logs_retention": (False, ["created_at", "id"], "0 0", None),
        "uq_audit_logs_purge_batch": (
            True,
            ["resource_id"],
            "0",
            "(((action)::text = 'retention.purge'::text) AND ((result)::text = 'success'::text))",
        ),
    }


async def _audit_writes(conn):
    assert await conn.fetchval("SELECT count(*) FROM audit_logs") == 0
    # 独立父记录没有成员等其他引用，拒删必须来自审计表自身。
    actor = await conn.fetchval("""
        INSERT INTO users(username, password_hash) VALUES ('audit_admin', 'fixture') RETURNING id
    """)
    tenant = await conn.fetchval("""
        INSERT INTO tenants(code,name) VALUES ('audit','Audit') RETURNING id
    """)
    other = await conn.fetchval("SELECT id FROM tenants WHERE code='lab'")
    assert isinstance(other, UUID) and other != tenant
    anonymous = await conn.fetchrow("""
        INSERT INTO audit_logs(action, resource_type, result)
        VALUES ('auth.login', 'user', 'failure')
        RETURNING id, created_at, actor_id, actor_username, tenant_id, resource_id, detail IS NULL
    """)
    assert isinstance(anonymous["id"], UUID) and anonymous["created_at"].tzinfo == UTC
    assert tuple(anonymous)[2:] == (None, None, None, None, True)
    # 普通动作同一资源可多次成功，摘要用合成计数，不传原始请求。
    ordinary = """
        INSERT INTO audit_logs(actor_id, actor_username, tenant_id, action, resource_type,
                               resource_id, result, detail, ip_address, user_agent)
        VALUES ($1, 'audit_admin', $2, 'device.enable', 'device',
                $3, 'success', '{"count":1}', '192.0.2.1', 'fixture')
        RETURNING actor_id, actor_username, tenant_id, detail->>'count',
                  host(ip_address), user_agent
    """
    batch = UUID(int=57)
    for _ in range(2):
        assert await conn.fetchrow(ordinary, actor, tenant, batch) == (
            actor,
            "audit_admin",
            tenant,
            "1",
            "192.0.2.1",
            "fixture",
        )
    purge = """
        INSERT INTO audit_logs(tenant_id, action, resource_type, resource_id, result)
        VALUES ($1, 'retention.purge', 'batch', $2, $3)
    """
    for outcome in ("failure", "failure", "success"):
        assert await conn.execute(purge, tenant, batch, outcome) == "INSERT 0 1"
    assert await conn.execute(purge, tenant, UUID(int=58), "success") == "INSERT 0 1"
    assert await conn.execute(purge, None, None, "failure") == "INSERT 0 1"

    missing = UUID(int=0)
    for sql, args, state, constraint in [
        (ordinary, (missing, tenant, batch), "23503", "fk_audit_logs_actor_id"),
        (ordinary, (actor, missing, batch), "23503", "fk_audit_logs_tenant_id"),
        ("DELETE FROM users WHERE id=$1", (actor,), "23503", "fk_audit_logs_actor_id"),
        ("DELETE FROM tenants WHERE id=$1", (tenant,), "23503", "fk_audit_logs_tenant_id"),
        (purge, (tenant, batch, "unknown"), "23514", "ck_audit_logs_result"),
        (purge, (tenant, None, "success"), "23514", "ck_audit_logs_purge_batch"),
        (purge, (tenant, batch, "success"), "23505", "uq_audit_logs_purge_batch"),
        (purge, (other, batch, "success"), "23505", "uq_audit_logs_purge_batch"),
    ]:
        # 每个反例单独回滚，避免一次违反约束让后续写入在失败事务中报错。
        with pytest.raises(asyncpg.IntegrityConstraintViolationError) as caught:
            async with conn.transaction():
                await conn.execute(sql, *args)
        assert (caught.value.sqlstate, caught.value.constraint_name) == (state, constraint)
    rows = await conn.fetch(
        """
        SELECT action, result, count(*) FROM audit_logs WHERE resource_id=$1 GROUP BY action, result
    """,
        batch,
    )
    assert {tuple(row) for row in rows} == {
        ("retention.purge", "failure", 2),
        ("retention.purge", "success", 1),
        ("device.enable", "success", 2),
    }


@pytest.mark.parametrize(
    ("before", "action", "target"), [("0006", "upgrade", "0007"), ("0007", "downgrade", "0006")]
)
def test_audit_ddl_rolls_back(allocation, before, action, target):
    _migrate(allocation, "empty", "upgrade", before)
    _migrate(allocation, before, action, target, error="ddl_interrupted")
    asyncio.run(_inspect(allocation, before))
