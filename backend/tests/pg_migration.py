"""模式 C 验证和模式 B 审计库准备共用的迁移进程。仅接收本轮分配，错误输出不包含连接信息。"""

import json
import sys

import asyncpg
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, event

from tests.pg_identity import DatabaseIdentity, IdentityError, verify_identity


async def check_schema(conn: asyncpg.Connection, target: DatabaseIdentity, expected: str) -> None:
    """在实际连接只读核对身份、对象所有权及修订。退出事务后才允许 Alembic 开始。"""
    await verify_identity(conn, target, "qa_migrate", "migration")
    async with conn.transaction(readonly=True):
        objects = await conn.fetch("""
            SELECT relname, relkind::text, relowner = current_user::regrole AS owned
            FROM pg_catalog.pg_class WHERE relnamespace = 'public'::regnamespace
        """)
        allowed = (
            {}
            if expected == "empty"
            else {
                "alembic_version": "r",
                "alembic_version_pkc": "i",
            }
        )
        if expected in {"0002", "0003", "0004", "0005", "0006", "0007"}:
            allowed.update(
                users="r",
                tenants="r",
                pk_users="i",
                pk_tenants="i",
                uq_users_username="i",
                uq_users_email="i",
                uq_tenants_code="i",
            )
        if expected in {"0003", "0004", "0005", "0006", "0007"}:
            allowed.update(
                roles="r",
                permissions="r",
                pk_roles="i",
                pk_permissions="i",
                uq_roles_code="i",
                uq_permissions_code="i",
                uq_permissions_resource_action="i",
            )
        if expected in {"0004", "0005", "0006", "0007"}:
            # 每个联合主键生成一个索引，普通外键不会额外生成索引。
            allowed.update(
                user_roles="r", role_permissions="r", pk_user_roles="i", pk_role_permissions="i"
            )
        if expected in {"0005", "0006", "0007"}:
            allowed.update(tenant_members="r", pk_tenant_members="i", uq_tenant_members_active="i")
        if expected in {"0006", "0007"}:
            allowed.update(
                refresh_tokens="r",
                pk_refresh_tokens="i",
                uq_refresh_tokens_token_hash="i",
                uq_refresh_tokens_id_user_id_family_id="i",
                idx_refresh_tokens_family="i",
                idx_refresh_tokens_user_active="i",
                idx_refresh_tokens_expiry="i",
            )
        if expected == "0007":
            allowed.update(
                audit_logs="r",
                pk_audit_logs="i",
                idx_audit_logs_tenant_time="i",
                idx_audit_logs_actor_time="i",
                idx_audit_logs_action_time="i",
                idx_audit_logs_retention="i",
                uq_audit_logs_purge_batch="i",
            )
        if {r["relname"]: r["relkind"] for r in objects} != allowed or any(
            not r["owned"] for r in objects
        ):
            raise IdentityError("unexpected_objects")
        if allowed:
            revisions = await conn.fetch("SELECT version_num FROM public.alembic_version")
            if [r[0] for r in revisions] != ([] if expected == "base" else [expected]):
                raise IdentityError("unexpected_revision")


def main() -> None:
    request = json.load(sys.stdin)
    target = DatabaseIdentity.model_validate(request["target"])
    config = Config("alembic.ini")
    verified = False

    async def verify(conn):
        nonlocal verified
        try:
            await check_schema(conn, target, request["expected"])
        except IdentityError as exc:
            # 只传递明确允许的拒绝分类，不转发底层异常。
            if str(exc) in {"database_ok", "unexpected_objects", "unexpected_revision"}:
                print(str(exc), flush=True)
            raise
        verified = True

    config.attributes["verify_connection"] = verify
    if request["interrupt"]:
        # 精确命中该次迁移的第一张表，避免在旧版 DDL 上误报新版回滚成功。
        first_ddl = {
            ("empty", "upgrade"): "CREATE TABLE users ",
            ("0002", "downgrade"): "DROP TABLE tenants",
            ("0002", "upgrade"): "CREATE TABLE roles ",
            ("0003", "downgrade"): "DROP TABLE permissions",
            ("0003", "upgrade"): "CREATE TABLE user_roles ",
            ("0004", "downgrade"): "DROP TABLE role_permissions",
            ("0004", "upgrade"): "CREATE TABLE tenant_members ",
            ("0005", "upgrade"): "CREATE TABLE refresh_tokens ",
            ("0006", "upgrade"): "CREATE TABLE audit_logs ",
            ("0007", "downgrade"): "DROP INDEX uq_audit_logs_purge_batch",
            ("0006", "downgrade"): "DROP INDEX idx_refresh_tokens_expiry",
            ("0005", "downgrade"): "DROP INDEX uq_tenant_members_active",
        }[request["expected"], request["action"]]

        @event.listens_for(Engine, "after_cursor_execute")
        def interrupt(conn, cursor, statement, parameters, context, executemany):
            if verified and statement.strip().startswith(first_ddl):
                print("ddl_interrupted", flush=True)
                raise RuntimeError("ddl_interrupted")

    operation = {"upgrade": command.upgrade, "downgrade": command.downgrade}[request["action"]]
    operation(config, request["revision"])
    if not verified:
        raise SystemExit("unverified")
    print("migrated")


if __name__ == "__main__":
    main()
