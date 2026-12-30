"""仅供受控首建事务使用。不按有效账号过滤，历史账号同样阻止初始化。"""

from uuid import UUID

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.role import Role
from app.models.user import User
from app.models.user_role import UserRole

ACTION = "user.bootstrap_admin"


async def platform_id(session: AsyncSession) -> UUID:
    return (
        await session.execute(select(Role.id).where(Role.code == "platform_admin"))
    ).scalar_one()


async def existing_state(session: AsyncSession):
    # 只需区分零、一、多条。不读取密码哈希，也不读取其他动作的审计详情。
    users = await session.execute(
        select(
            User.id,
            User.username,
            User.is_platform_admin,
            User.must_change_password,
            User.status,
            User.deleted_at,
            User.auth_version,
            User.failed_login_count,
            User.last_login_at,
        ).limit(2)
    )
    links = await session.execute(select(UserRole.user_id, UserRole.role_id).limit(2))
    successes = await session.scalars(
        select(AuditLog.resource_id)
        .where(AuditLog.action == ACTION, AuditLog.result == "success")
        .limit(2)
    )
    return users.all(), links.all(), successes.all()


async def create_admin(session: AsyncSession, username: str, password_hash: str) -> UUID:
    statement = (
        insert(User.__table__)
        .values(
            username=username,
            password_hash=password_hash,
            is_platform_admin=True,
            must_change_password=True,
        )
        .returning(User.id)
    )
    return (await session.execute(statement)).scalar_one()


async def bind_admin(session: AsyncSession, user_id: UUID, role_id: UUID) -> None:
    await session.execute(insert(UserRole).values(user_id=user_id, role_id=role_id))


async def append_audit(session: AsyncSession, *, user_id: UUID | None, reason: str | None) -> None:
    # 离线系统动作没有已认证的操作人。禁止将输入用户名或回滚掉的账号当成 actor。
    await session.execute(
        insert(AuditLog.__table__)
        .inline()
        .values(
            action=ACTION,
            resource_type="user",
            resource_id=user_id,
            result="success" if reason is None else "failure",
            detail={"role": "platform_admin"} if reason is None else {"reason": reason},
        )
    )
