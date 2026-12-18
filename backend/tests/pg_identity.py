"""TC-DB-002：在实际使用的 PostgreSQL 16 连接上复核登记和权限。"""

import asyncio
from typing import Annotated, Literal

import asyncpg
from pydantic import BaseModel, Field
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine

Identifier = Annotated[str, Field(pattern=r"^[a-z_][a-z0-9_]{0,62}$")]


class DatabaseIdentity(BaseModel, extra="forbid", frozen=True):
    cluster_name: Identifier
    database: Identifier
    database_oid: int = Field(strict=True, gt=0, le=2**32 - 1)
    database_owner: Identifier
    schema_name: Identifier


class IdentityError(RuntimeError):
    """只报告拒绝原因，不回显连接信息或驱动异常。"""


# 只允许独立登录角色。禁止任何显式成员关系，包含仅允许 SET ROLE 的授权。
# 所有查询使用系统目录，不能由目标 schema 中的同名对象接管。
_CHECK = """
SELECT
    current_setting('server_version_num')::int / 10000 = 16
        AND current_setting('cluster_name') = $1 AS instance_ok,
    d.datname = $2 AND d.oid = $3 AND pg_get_userbyid(d.datdba) = $4 AS database_ok,
    session_user = $5 AND current_user = $5 AS login_ok,
    has_schema_privilege(n.oid, 'USAGE') AS schema_ok,
    r.rolcanlogin AND NOT (r.rolsuper OR r.rolcreaterole OR r.rolreplication
        OR r.rolbypassrls) AND r.rolcreatedb = $7 AS attributes_ok,
    NOT EXISTS (SELECT FROM pg_auth_members WHERE member = r.oid) AS membership_ok,
    NOT EXISTS (
        SELECT FROM pg_database other WHERE other.datallowconn AND other.oid <> d.oid
        AND has_database_privilege(other.oid, 'CONNECT')
    ) AS other_databases_ok,
    has_database_privilege(d.oid, 'CONNECT') AND d.datdba <> r.oid
        AND NOT has_database_privilege(d.oid, 'CREATE,TEMP') AS database_acl_ok,
    has_schema_privilege(n.oid, 'CREATE') = $8 AND NOT EXISTS (
        SELECT FROM pg_namespace s WHERE s.nspowner = r.oid
        OR (s.oid <> n.oid AND has_schema_privilege(s.oid, 'CREATE'))
    ) AS schema_acl_ok,
    NOT EXISTS (
        SELECT FROM pg_default_acl a, LATERAL aclexplode(a.defaclacl) p
        WHERE p.grantee IN (0, r.oid) AND p.grantee <> a.defaclrole
    ) AS defaults_ok,
    NOT EXISTS (
        SELECT FROM pg_class c JOIN pg_namespace s ON s.oid = c.relnamespace
        WHERE s.nspname NOT IN ('pg_catalog', 'information_schema')
        AND c.relkind IN ('r','p','v','m','f','S')
        AND (c.relowner = r.oid
            OR has_table_privilege(c.oid,'TRUNCATE,REFERENCES,TRIGGER')
            OR ($9 AND (has_table_privilege(c.oid,'INSERT,UPDATE,DELETE')
                OR (c.relkind = 'S' AND has_sequence_privilege(c.oid, 'USAGE,UPDATE'))
                OR has_any_column_privilege(c.oid,'INSERT,UPDATE,REFERENCES'))))
    ) AS objects_ok
FROM pg_database d, pg_roles r, pg_namespace n
WHERE d.datname = current_database() AND r.rolname = current_user AND n.nspname = $6
"""


async def verify_identity(
    conn: asyncpg.Connection,
    target: DatabaseIdentity,
    role: str,
    purpose: Literal["probe", "application", "migration", "manager"],
) -> None:
    """先检查连接实际使用的 schema，再固定本次只读事务的查询路径。"""
    if purpose not in {"probe", "application", "migration", "manager"}:
        raise IdentityError("purpose")
    try:
        async with asyncio.timeout(10), conn.transaction(readonly=True):
            schema = await conn.fetchval("SELECT pg_catalog.current_schema()", timeout=5)
            if schema != target.schema_name:
                raise IdentityError("schema_ok")
            # 保留原始有效 schema，同时确保检查本身只调用系统函数。
            await conn.execute("SET LOCAL search_path = pg_catalog, pg_temp", timeout=5)
            result = await conn.fetchrow(
                _CHECK,
                target.cluster_name,
                target.database,
                target.database_oid,
                target.database_owner,
                role,
                target.schema_name,
                purpose == "manager",
                purpose == "migration",
                purpose == "probe",
                timeout=5,
            )
    except (asyncpg.PostgresError, asyncpg.InterfaceError, OSError, TimeoutError):
        raise IdentityError("catalog_check") from None
    if result is None:
        raise IdentityError("missing_identity")
    for check, passed in result.items():
        if (
            check in {"other_databases_ok", "database_acl_ok", "schema_acl_ok"}
            and purpose == "manager"
        ):
            continue
        if check == "objects_ok" and purpose == "migration":
            continue
        if passed is not True:
            raise IdentityError(check)


def guard_pool(
    engine: AsyncEngine,
    target: DatabaseIdentity,
    role: str,
    *,
    purpose: Literal["probe", "application"] = "probe",
) -> None:
    """每次取连接都验证，包括旧池、首次连接和 dispose 后的新连接。"""

    @event.listens_for(engine.sync_engine, "checkout")
    def check(dbapi_connection, connection_record, connection_proxy):
        dbapi_connection.run_async(lambda conn: verify_identity(conn, target, role, purpose))
