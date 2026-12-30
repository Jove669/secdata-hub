"""全局预置字典读写，不涉及用户归属或请求判权。"""

from typing import NamedTuple

from sqlalchemy import insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.permission import Permission
from app.models.role import Role
from app.models.role_permission import RolePermission


class Catalog(NamedTuple):
    roles: set[tuple[str, str, str, bool]]
    permissions: set[tuple[str, str, str]]
    grants: set[tuple[str, str]]


async def acquire_seed_lock(session: AsyncSession) -> bool:
    # 固定命名空间 SDH 与角色初始化编号。事务结束自动释放，仅协调遵守约定的写入方。
    await session.execute(text("SET LOCAL search_path = pg_catalog, public, pg_temp"))
    await session.execute(text("SET LOCAL lock_timeout = '3s'"))
    return bool(await session.scalar(text("SELECT pg_try_advisory_xact_lock(5456968, 1)")))


async def read_catalog(session: AsyncSession) -> Catalog:
    roles = await session.execute(select(Role.code, Role.name, Role.scope, Role.is_system))
    permissions = await session.execute(
        select(Permission.code, Permission.resource, Permission.action)
    )
    grants = await session.execute(
        select(Role.code, Permission.code)
        .select_from(RolePermission)
        .join(Role, Role.id == RolePermission.role_id)
        .join(Permission, Permission.id == RolePermission.permission_id)
    )
    return Catalog(set(roles), set(permissions), set(grants))


async def insert_catalog(session: AsyncSession, catalog: Catalog) -> None:
    # 用数据库返回的编码找 UUID，不假定批量 INSERT 的返回顺序。
    permissions = await session.execute(
        insert(Permission).returning(Permission.code, Permission.id),
        [dict(code=c, resource=r, action=a) for c, r, a in sorted(catalog.permissions)],
    )
    roles = await session.execute(
        insert(Role).returning(Role.code, Role.id),
        [dict(code=c, name=n, scope=s, is_system=b) for c, n, s, b in sorted(catalog.roles)],
    )
    permission_ids = dict(permissions.all())
    role_ids = dict(roles.all())
    await session.execute(
        insert(RolePermission),
        [
            dict(role_id=role_ids[role], permission_id=permission_ids[permission])
            for role, permission in sorted(catalog.grants)
        ],
    )
