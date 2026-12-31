"""登录所需的最少字段。写入方先取得对应的用户行锁。"""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.refresh_token import RefreshToken
from app.models.user import User


@dataclass(frozen=True)
class Account:
    id: UUID
    password_hash: str = field(repr=False)
    auth_version: int
    status: str
    failed_login_count: int
    must_change_password: bool


async def read_account(
    session: AsyncSession, username: str, *, lock_id: UUID | None = None
) -> Account | None:
    # 只取列，避免从 ORM 身份映射拿到等锁前的对象。
    query = select(
        User.id,
        User.password_hash,
        User.auth_version,
        User.status,
        User.failed_login_count,
        User.must_change_password,
    ).where(User.username == username, User.deleted_at.is_(None))
    if lock_id is not None:
        query = query.where(User.id == lock_id).with_for_update()
    row = (await session.execute(query)).one_or_none()
    return Account(*row) if row is not None else None


async def save_success(session: AsyncSession, user_id: UUID, now: datetime) -> None:
    await session.execute(
        update(User).where(User.id == user_id).values(failed_login_count=0, last_login_at=now)
    )


async def save_failure(
    session: AsyncSession, user_id: UUID, count: int, locked_at: datetime | None
) -> None:
    statement = update(User).where(User.id == user_id).values(failed_login_count=count)
    if locked_at is not None:
        # CHECK 要求次数、状态和时间同时改变，不能先单独写入 5。
        statement = statement.values(
            status="locked", locked_at=locked_at, auth_version=User.auth_version + 1
        )
    await session.execute(statement)


async def revoke_on_lock(session: AsyncSession, user_id: UUID, now: datetime) -> None:
    # 不按登录族单独定位，也不覆盖 rotated 等历史撤销原因。
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now, revoked_reason="account_locked")
    )
