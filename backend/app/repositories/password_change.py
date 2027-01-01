"""本人改密的用户快照与原子写入，事务由服务层管理。"""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.refresh_token import RefreshToken
from app.models.user import User


@dataclass(frozen=True)
class Snapshot:
    id: UUID
    username: str
    password_hash: str = field(repr=False)
    auth_version: int
    status: str
    must_change_password: bool


async def read_user(session: AsyncSession, user_id: UUID, *, lock: bool) -> Snapshot | None:
    # 只按认证身份查本人。使用列查询，避免 ORM 缓存遮住等待行锁期间的变化。
    query = select(
        User.id,
        User.username,
        User.password_hash,
        User.auth_version,
        User.status,
        User.must_change_password,
    ).where(User.id == user_id, User.deleted_at.is_(None))
    if lock:
        query = query.with_for_update()
    row = (await session.execute(query)).one_or_none()
    return Snapshot(*row) if row is not None else None


async def replace_password(session: AsyncSession, current: Snapshot, digest: str) -> None:
    # 改密不等于成功登录，不能顺便清掉连续登录失败次数或覆盖上次登录时间。
    rows = await session.execute(
        update(User)
        .where(
            User.id == current.id,
            User.auth_version == current.auth_version,
            User.status == "active",
            User.deleted_at.is_(None),
        )
        .values(
            password_hash=digest, must_change_password=False, auth_version=User.auth_version + 1
        )
        .returning(User.auth_version)
    )
    if rows.scalar_one() != current.auth_version + 1:
        raise RuntimeError("未确认认证版本更新")


async def revoke_all(session: AsyncSession, user_id: UUID, now: datetime) -> None:
    # 在用户锁内覆盖本人所有登录族。保留 rotated、logout 等历史原因与轮转指针。
    active = (
        RefreshToken.user_id == user_id,
        RefreshToken.revoked_at.is_(None),
        RefreshToken.revoked_reason.is_(None),
    )
    await session.execute(
        update(RefreshToken).where(*active).values(revoked_at=now, revoked_reason="password_change")
    )
    # 允许原本就没有刷新凭证的受限用户，不能允许仍有可刷新的记录。
    if await session.scalar(select(RefreshToken.id).where(*active).limit(1)) is not None:
        raise RuntimeError("未完全撤销刷新记录")
