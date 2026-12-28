"""模式 C 专用迁移进程。仅接收本轮分配，错误输出不包含连接信息。"""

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
        if expected == "0002":
            allowed.update(
                users="r",
                tenants="r",
                pk_users="i",
                pk_tenants="i",
                uq_users_username="i",
                uq_users_email="i",
                uq_tenants_code="i",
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
        # 只在本进程注入故障，确认第一条业务 DDL 已执行后再中断事务。
        @event.listens_for(Engine, "after_cursor_execute")
        def interrupt(conn, cursor, statement, parameters, context, executemany):
            if verified and statement.strip().startswith(
                ("CREATE TABLE users ", "DROP TABLE tenants")
            ):
                print("ddl_interrupted", flush=True)
                raise RuntimeError("ddl_interrupted")

    operation = {"upgrade": command.upgrade, "downgrade": command.downgrade}[request["action"]]
    operation(config, request["revision"])
    if not verified:
        raise SystemExit("unverified")
    print("migrated")


if __name__ == "__main__":
    main()
