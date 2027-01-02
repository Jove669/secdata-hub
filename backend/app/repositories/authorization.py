"""请求级授权使用的列查询。调用方持有业务事务，不复用 ORM 缓存。"""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.permission import Permission
from app.models.role import Role
from app.models.role_permission import RolePermission
from app.models.tenant import Tenant
from app.models.tenant_member import TenantMember
from app.models.user import User
from app.models.user_role import UserRole


@dataclass(frozen=True)
class Actor:
    status: str
    version: int
    restricted: bool
    platform_flag: bool


@dataclass(frozen=True)
class Member:
    id: UUID
    user_id: UUID
    role_id: UUID


async def actor(session: AsyncSession, user_id: UUID, *, lock: bool) -> Actor | None:
    query = select(
        User.status, User.auth_version, User.must_change_password, User.is_platform_admin
    ).where(User.id == user_id, User.deleted_at.is_(None))
    if lock:
        query = query.with_for_update(read=True)
    row = (await session.execute(query)).one_or_none()
    return Actor(*row) if row else None


async def tenant_status(session: AsyncSession, tenant_id: UUID, *, lock: bool) -> str | None:
    query = select(Tenant.status).where(Tenant.id == tenant_id, Tenant.deleted_at.is_(None))
    if lock:
        # 修改租户时直接取写锁，避免两个事务同时尝试从共享锁升级。
        query = query.with_for_update()
    return await session.scalar(query)


async def members(
    session: AsyncSession, tenant_id: UUID, user_id: UUID, member_id: UUID | None, *, lock: bool
) -> tuple[Member, ...]:
    match = TenantMember.user_id == user_id
    if member_id is not None:
        match = or_(match, TenantMember.id == member_id)
    # 租户和有效期条件必须同时约束调用人及子目标，不能让 OR 绕开其中一项。
    query = (
        select(TenantMember.id, TenantMember.user_id, TenantMember.role_id)
        .where(
            TenantMember.tenant_id == tenant_id,
            TenantMember.removed_at.is_(None),
            match,
        )
        .order_by(TenantMember.id)
    )
    if lock:
        query = query.with_for_update()
    return tuple(Member(*row) for row in await session.execute(query))


async def has_membership(
    session: AsyncSession, user_id: UUID, allowed_roles: frozenset[str]
) -> bool:
    # 只用于区分无任何成员身份和显式越界，不把别处的角色带回目标范围。
    query = (
        select(TenantMember.id)
        .join(Tenant, Tenant.id == TenantMember.tenant_id)
        .join(Role, Role.id == TenantMember.role_id)
        .where(
            TenantMember.user_id == user_id,
            TenantMember.removed_at.is_(None),
            Tenant.deleted_at.is_(None),
            Role.scope == "tenant",
            Role.code.in_(allowed_roles),
            Role.is_system.is_(True),
        )
        .limit(1)
    )
    return await session.scalar(query) is not None


async def platform_role(session: AsyncSession, user_id: UUID, *, lock: bool) -> UUID | None:
    query = (
        select(UserRole.role_id)
        .join(Role, Role.id == UserRole.role_id)
        .where(
            UserRole.user_id == user_id,
            Role.scope == "platform",
            Role.code == "platform_admin",
            Role.is_system.is_(True),
        )
    )
    if lock:
        query = query.with_for_update(read=True, of=UserRole)
    return (await session.execute(query)).scalar_one_or_none()


async def grants(
    session: AsyncSession, role_id: UUID, scope: str
) -> tuple[str, frozenset[str]] | None:
    # LEFT JOIN 区分角色不存在和角色存在但已无权限，二者都不能放行。
    query = (
        select(Role.code, Permission.code)
        .outerjoin(RolePermission, RolePermission.role_id == Role.id)
        .outerjoin(Permission, Permission.id == RolePermission.permission_id)
        .where(Role.id == role_id, Role.is_system.is_(True), Role.scope == scope)
    )
    rows = (await session.execute(query)).all()
    if not rows:
        return None
    return rows[0][0], frozenset(code for _, code in rows if code is not None)


async def member_role(session: AsyncSession, tenant_id: UUID, member_id: UUID) -> str | None:
    # 仅在已授权并锁定子目标后读取，变更前后都按实际归属查库。
    return await session.scalar(
        select(Role.code)
        .join(TenantMember, TenantMember.role_id == Role.id)
        .where(
            TenantMember.id == member_id,
            TenantMember.tenant_id == tenant_id,
            TenantMember.removed_at.is_(None),
            Role.scope == "tenant",
            Role.is_system.is_(True),
        )
    )
