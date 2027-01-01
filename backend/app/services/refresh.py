"""普通登录首发与刷新轮转。轮转自行管理事务，拒绝重放也必须提交。"""

import logging
import re
import secrets
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import Enum
from hashlib import sha256
from ipaddress import IPv4Address, IPv6Address
from typing import Literal
from uuid import UUID, uuid4

from pydantic import SecretBytes, SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.logging import get_logger
from app.repositories.refresh import (
    Owner,
    Record,
    insert_record,
    lock_record,
    mark_rotated,
    revoke_family,
)
from app.services.access import Identity, issue_access
from app.services.audit import AuditWriteError, record_refresh_outage, record_replay


async def issue_initial_refresh(session: AsyncSession, user_id: UUID) -> SecretStr:
    """仅在普通用户通过锁内复核后调用，提交前不得向客户端交付。"""
    if not session.in_transaction() or not session.is_active:
        raise RuntimeError("刷新凭证首发需要有效事务")
    # 每次普通登录建立独立的族。摘要用于精确查找，随机原文不能传入 SQL。
    token = SecretStr(secrets.token_urlsafe(32))
    digest = sha256(token.get_secret_value().encode("ascii")).hexdigest()
    # 在拿到用户锁后取同一个 UTC 时刻，避免等待行锁消耗凭证有效期。
    issued_at = datetime.now(UTC)
    await insert_record(
        session,
        user_id=user_id,
        family_id=uuid4(),
        digest=digest,
        issued_at=issued_at,
        expires_at=issued_at + timedelta(days=7),
    )
    return token


class Rejected(Enum):
    INVALID = "REFRESH_TOKEN_INVALID"
    REVOKED = "REFRESH_TOKEN_REVOKED"
    EXPIRED = "REFRESH_TOKEN_EXPIRED"
    REUSED = "REFRESH_TOKEN_REUSED"


class RefreshUnavailable(RuntimeError):
    """依赖故障或提交结果不明。不得再次使用原凭证。"""


@dataclass(frozen=True)
class Refreshed:
    access_token: SecretStr = field(repr=False)
    refresh_token: SecretStr = field(repr=False)


async def _rotate_locked(
    session: AsyncSession,
    owner: Owner,
    old: Record,
    secret: SecretBytes,
    peer_ip: IPv4Address | IPv6Address,
    user_agent: str | None,
) -> Refreshed | Rejected:
    # 等锁可能跨过到期时刻。已经轮转的历史即使过期，仍要触发整族处置。
    now = datetime.now(UTC)
    if old.revoked_reason == "rotated":
        await revoke_family(session, old, now)
        await record_replay(
            session,
            user_id=owner.id,
            family_id=old.family_id,
            peer_ip=peer_ip,
            user_agent=user_agent,
        )
        # 返回拒绝让外层正常提交。这里抛异常会连同撤销、审计一起回滚。
        return Rejected.REUSED
    if (
        old.revoked_at is not None
        or old.revoked_reason is not None
        or old.replaced_by_id is not None
        or owner.status != "active"
        or owner.deleted_at is not None
        or owner.must_change_password
    ):
        return Rejected.REVOKED
    if now >= old.expires_at:
        return Rejected.EXPIRED

    # 先插入后继再回写旧行，保证两个方向的外键在每条语句结束时都成立。
    token = SecretStr(secrets.token_urlsafe(32))
    successor = await insert_record(
        session,
        user_id=owner.id,
        family_id=old.family_id,
        parent_id=old.id,
        digest=sha256(token.get_secret_value().encode("ascii")).hexdigest(),
        issued_at=now,
        expires_at=now + timedelta(days=7),
    )
    await mark_rotated(session, old, successor, now)
    access = issue_access(Identity(owner.id, owner.auth_version, False), secret)
    return Refreshed(access, token)


async def alert(
    event: Literal["refresh_replay", "refresh_unavailable", "logout_unavailable"],
) -> None:
    # 只发已登记的固定事件。运行日志输出故障不改变已提交的拒绝结果。
    with suppress(Exception):
        log = get_logger()
        if log.is_enabled_for(logging.ERROR):
            await log.aerror(event)
        else:
            await log.acritical(event)


def refresh_digest(token: SecretStr | None) -> str | None:
    # 32 字节的无填充 URL 安全编码恰好占 43 个字符。非法输入不查库。
    raw = token.get_secret_value() if isinstance(token, SecretStr) else None
    if type(raw) is not str or not re.fullmatch(r"[a-zA-Z0-9_-]{43}", raw):
        return None
    return sha256(raw.encode("ascii")).hexdigest()


async def rotate(
    factory: async_sessionmaker[AsyncSession],
    token: SecretStr | None,
    *,
    secret: SecretBytes,
    peer_ip: IPv4Address | IPv6Address,
    user_agent: str | None,
) -> Refreshed | Rejected:
    """供通过来源和 CSRF 校验的入口调用。peer_ip 必须来自已核验的连接。"""
    digest = refresh_digest(token)
    if digest is None:
        return Rejected.INVALID
    target = None
    try:
        async with factory() as session, session.begin():
            try:
                pair = await lock_record(session, digest)
                if pair is None:
                    return Rejected.INVALID
                owner, old = pair
                target = owner.id
                result = await _rotate_locked(session, owner, old, secret, peer_ip, user_agent)
            except AuditWriteError:
                raise
            except Exception:
                # 独立失败记录只适用于业务事务明确回滚。退出上下文的提交异常不进此分支。
                await session.rollback()
                async with factory() as audit, audit.begin():
                    await record_refresh_outage(audit, target)
                raise
    except Exception:
        await alert("refresh_unavailable")
        raise RefreshUnavailable("DEPENDENCY_UNAVAILABLE") from None
    if result is Rejected.REUSED:
        await alert("refresh_replay")
    return result
