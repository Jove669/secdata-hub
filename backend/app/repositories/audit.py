"""审计写入所需的最小读写，不接管调用方的事务。"""

from ipaddress import IPv4Address, IPv6Address
from uuid import UUID

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.user import User


async def lookup_username(session: AsyncSession, user_id: UUID) -> str | None:
    # 只查已定位账号的名称，不读取密码哈希，也不从请求复制名称。
    return await session.scalar(select(User.username).where(User.id == user_id))


async def insert_login(
    session: AsyncSession,
    *,
    actor_id: UUID | None,
    actor_username: str | None,
    resource_id: UUID | None,
    result: str,
    detail: dict[str, str] | None,
) -> UUID:
    statement = (
        insert(AuditLog.__table__)
        .values(
            action="auth.login",
            resource_type="user",
            actor_id=actor_id,
            actor_username=actor_username,
            resource_id=resource_id,
            result=result,
            detail=detail,
        )
        .returning(AuditLog.id)
    )
    # RETURNING 拿到本次写入的编号。此时外层仍可以回滚业务与审计。
    rows = await session.execute(statement)
    return rows.scalar_one()


async def insert_account_lock(session: AsyncSession, user_id: UUID) -> None:
    rows = await session.execute(
        insert(AuditLog.__table__)
        .values(
            action="user.lock",
            resource_type="user",
            resource_id=user_id,
            result="success",
            detail={"reason": "FAILED_LOGIN_LIMIT"},
        )
        .returning(AuditLog.id)
    )
    # 必需审计即使静默丢行也要让上层回滚。
    rows.scalar_one()


async def insert_refresh_failure(
    session: AsyncSession,
    *,
    user_id: UUID | None,
    family_id: UUID | None = None,
    ip: IPv4Address | IPv6Address | None = None,
    agent: str | None = None,
) -> None:
    # 只有已核验的重放才带族号。失败来人不能作为账号本人写入 actor。
    detail = {"reason": "DEPENDENCY_UNAVAILABLE"}
    if family_id is not None:
        detail = {"reason": "REFRESH_TOKEN_REUSED", "family_id": str(family_id)}
    rows = await session.execute(
        insert(AuditLog.__table__)
        .values(
            action="auth.refresh_replay" if family_id is not None else "auth.refresh",
            resource_type="user",
            resource_id=user_id,
            result="failure",
            detail=detail,
            ip_address=ip,
            user_agent=agent,
        )
        .returning(AuditLog.id)
    )
    rows.scalar_one()


async def insert_logout(
    session: AsyncSession,
    *,
    user_id: UUID | None,
    username: str | None,
    result: str,
    reason: str,
) -> None:
    # user_id 是已核实的目标。只有同时核实了身份才会提供用户名快照。
    rows = await session.execute(
        insert(AuditLog.__table__)
        .values(
            action="auth.logout",
            resource_type="user",
            resource_id=user_id,
            actor_id=user_id if username is not None else None,
            actor_username=username,
            result=result,
            detail={"reason": reason},
        )
        .returning(AuditLog.id)
    )
    rows.scalar_one()


async def insert_password_change(
    session: AsyncSession, *, user_id: UUID | None, username: str | None, result: str, reason: str
) -> None:
    rows = await session.execute(
        insert(AuditLog.__table__)
        .values(
            action="auth.change_password",
            resource_type="user",
            resource_id=user_id,
            actor_id=user_id if username is not None else None,
            actor_username=username,
            result=result,
            detail={"reason": reason},
        )
        .returning(AuditLog.id)
    )
    rows.scalar_one()


async def insert_operation(
    session: AsyncSession,
    *,
    actor_id: UUID | None,
    username: str | None,
    tenant_id: UUID | None,
    action: str,
    resource_type: str,
    resource_id: UUID | None,
    result: str,
    detail: dict[str, str],
) -> None:
    rows = await session.execute(
        insert(AuditLog.__table__)
        .values(
            actor_id=actor_id,
            actor_username=username,
            tenant_id=tenant_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            result=result,
            detail=detail,
        )
        .returning(AuditLog.id)
    )
    rows.scalar_one()
