"""刷新记录仓储。只接收摘要，事务由持有用户行锁的服务管理。"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.refresh_token import RefreshToken
from app.models.user import User


async def insert_record(
    session: AsyncSession,
    *,
    user_id: UUID,
    family_id: UUID,
    digest: str,
    issued_at: datetime,
    expires_at: datetime,
    parent_id: UUID | None = None,
) -> UUID:
    # 首发和轮转共用插入检查。用 RETURNING 确认写入一行，不能把零行当成签发成功。
    statement = (
        insert(RefreshToken.__table__)
        .values(
            user_id=user_id,
            family_id=family_id,
            parent_id=parent_id,
            token_hash=digest,
            issued_at=issued_at,
            expires_at=expires_at,
        )
        # 冲突时不触发可能携带摘要的唯一约束报错。零行仍由 scalar_one 拒绝并回滚。
        .on_conflict_do_nothing(index_elements=[RefreshToken.token_hash])
        .returning(RefreshToken.id)
    )
    return (await session.execute(statement)).scalar_one()


@dataclass(frozen=True)
class Owner:
    id: UUID
    status: str
    auth_version: int
    must_change_password: bool
    deleted_at: datetime | None


@dataclass(frozen=True)
class Record:
    id: UUID
    user_id: UUID
    family_id: UUID
    expires_at: datetime
    revoked_at: datetime | None
    revoked_reason: str | None
    replaced_by_id: UUID | None


async def lock_owner(session: AsyncSession, user_id: UUID) -> Owner | None:
    owner = (
        await session.execute(
            select(
                User.id, User.status, User.auth_version, User.must_change_password, User.deleted_at
            )
            .where(User.id == user_id)
            .with_for_update()
        )
    ).one_or_none()
    return Owner(*owner) if owner is not None else None


async def lock_record(session: AsyncSession, digest: str) -> tuple[Owner, Record] | None:
    # 第一次查询只定位。不能先锁凭证，否则会与先锁用户的改密、锁定操作互相等待。
    pointer = (
        await session.execute(
            select(RefreshToken.id, RefreshToken.user_id, RefreshToken.family_id).where(
                RefreshToken.token_hash == digest
            )
        )
    ).one_or_none()
    if pointer is None:
        return None
    # 包括软删除账号。提前过滤会漏掉旧凭证重放。只选列，避免复用等锁前的 ORM 对象。
    owner = await lock_owner(session, pointer.user_id)
    if owner is None:
        return None
    row = (
        await session.execute(
            select(
                RefreshToken.id,
                RefreshToken.user_id,
                RefreshToken.family_id,
                RefreshToken.expires_at,
                RefreshToken.revoked_at,
                RefreshToken.revoked_reason,
                RefreshToken.replaced_by_id,
            )
            .where(
                RefreshToken.id == pointer.id,
                RefreshToken.user_id == owner.id,
                RefreshToken.family_id == pointer.family_id,
                RefreshToken.token_hash == digest,
            )
            .with_for_update()
        )
    ).one_or_none()
    return (owner, Record(*row)) if row is not None else None


async def mark_rotated(session: AsyncSession, old: Record, successor: UUID, now: datetime) -> None:
    rows = await session.execute(
        update(RefreshToken)
        .where(
            RefreshToken.id == old.id,
            RefreshToken.user_id == old.user_id,
            RefreshToken.family_id == old.family_id,
            RefreshToken.revoked_at.is_(None),
            RefreshToken.revoked_reason.is_(None),
            RefreshToken.replaced_by_id.is_(None),
        )
        .values(revoked_at=now, revoked_reason="rotated", replaced_by_id=successor)
        .returning(RefreshToken.id)
    )
    # 必须确认旧行也更新了，否则新行会成为孤立的可用凭证。
    rows.scalar_one()


async def revoke_family(session: AsyncSession, old: Record, now: datetime) -> None:
    # 只撤销该用户同族的剩余记录，保留 rotated 等历史原因。
    active = (
        RefreshToken.user_id == old.user_id,
        RefreshToken.family_id == old.family_id,
        RefreshToken.revoked_at.is_(None),
        RefreshToken.revoked_reason.is_(None),
    )
    await session.execute(
        update(RefreshToken).where(*active).values(revoked_at=now, revoked_reason="reuse_detected")
    )
    # 已无可撤销行也可能是再次重放。只有仍有活跃行时才拒绝确认处置。
    if await session.scalar(select(RefreshToken.id).where(*active).limit(1)) is not None:
        raise RuntimeError("刷新记录撤销不完整")


async def revoke_current(session: AsyncSession, current: Record, now: datetime) -> None:
    # 退出只改刚刚锁定的有效行。必须确认写入，否则不能记为成功撤销。
    rows = await session.execute(
        update(RefreshToken)
        .where(
            RefreshToken.id == current.id,
            RefreshToken.user_id == current.user_id,
            RefreshToken.family_id == current.family_id,
            RefreshToken.revoked_at.is_(None),
            RefreshToken.revoked_reason.is_(None),
            RefreshToken.replaced_by_id.is_(None),
            RefreshToken.expires_at > now,
        )
        .values(revoked_at=now, revoked_reason="logout")
        .returning(RefreshToken.id)
    )
    rows.scalar_one()
