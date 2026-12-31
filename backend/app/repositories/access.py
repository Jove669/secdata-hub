"""按签名保护的用户编号读取最新账户状态，不加载密码或租户信息。"""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User


@dataclass(frozen=True)
class AccessState:
    status: str
    auth_version: int
    must_change_password: bool


async def read_state(session: AsyncSession, user_id: UUID) -> AccessState | None:
    query = select(User.status, User.auth_version, User.must_change_password).where(
        User.id == user_id, User.deleted_at.is_(None)
    )
    row = (await session.execute(query)).one_or_none()
    return AccessState(*row) if row is not None else None
