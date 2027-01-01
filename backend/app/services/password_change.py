"""本人改密。普通和受限身份都须验证旧密码，成功后必须重新登录。"""

import asyncio
import logging
from contextlib import suppress
from datetime import UTC, datetime
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from argon2.profiles import RFC_9106_LOW_MEMORY
from pydantic import SecretBytes, SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.logging import get_logger
from app.repositories import password_change as store
from app.services.access import AccessError, Action, Identity, authenticate, recheck_token
from app.services.audit import AuditWriteError, PasswordOutcome, record_password_change
from app.services.password_policy import eligible

_HASHER = PasswordHasher.from_parameters(RFC_9106_LOW_MEMORY)


class PasswordChangeError(Exception):
    """只携带固定错误码，禁止将输入或内部异常转交上层。"""


def _prepare(
    snapshot: store.Snapshot, old_password: SecretStr | None, new_password: SecretStr | None
) -> SecretStr | PasswordOutcome:
    # 此函数在线程内运行。不要在事件循环中做 Argon2id，也不要持锁等待它完成。
    old = old_password.get_secret_value() if isinstance(old_password, SecretStr) else None
    new = new_password.get_secret_value() if isinstance(new_password, SecretStr) else None
    if (
        type(old) is not str
        or not old
        or type(new) is not str
        or not eligible(snapshot.username, new)
        or old == new
    ):
        return PasswordOutcome.INVALID
    # 历史密码无需符合新策略，但孤立代理码无法编码，属于输入错误。
    try:
        old.encode("utf-8")
    except UnicodeEncodeError:
        return PasswordOutcome.INVALID
    # 与登录使用同一参数集。损坏的哈希或异常成本不能误判为用户输错密码。
    if _HASHER.check_needs_rehash(snapshot.password_hash):
        raise RuntimeError("密码参数不匹配")
    try:
        _HASHER.verify(snapshot.password_hash, old)
    except VerifyMismatchError:
        return PasswordOutcome.WRONG
    return SecretStr(_HASHER.hash(new))


def _auth_failure(exc: AccessError) -> PasswordOutcome:
    for outcome in (PasswordOutcome.MISSING, PasswordOutcome.EXPIRED, PasswordOutcome.REVOKED):
        if exc.args == (outcome.value,):
            return outcome
    return PasswordOutcome.UNAVAILABLE


async def _apply(
    session: AsyncSession,
    identity: Identity,
    token: SecretStr,
    secret: SecretBytes,
    snapshot: store.Snapshot,
    prepared: SecretStr | PasswordOutcome,
) -> PasswordOutcome:
    current = await store.read_user(session, identity.user_id, lock=True)
    # 快照包含原哈希、用户名、状态、用途标记和版本。排队期间任一变化都须放弃旧结果。
    if current is None or current != snapshot:
        return PasswordOutcome.REVOKED
    try:
        recheck_token(token, secret, identity)
    except AccessError as exc:
        return _auth_failure(exc)
    if isinstance(prepared, PasswordOutcome):
        return prepared
    await store.replace_password(session, current, prepared.get_secret_value())
    await store.revoke_all(session, current.id, datetime.now(UTC))
    return PasswordOutcome.CHANGED


async def _record_failure(
    factory: async_sessionmaker[AsyncSession], target: UUID | None, outcome: PasswordOutcome
) -> None:
    # 仅在业务写入开始前或已明确回滚后调用。提交结果不明时不能据此推断失败。
    async with factory() as audit, audit.begin():
        await record_password_change(audit, user_id=target, outcome=outcome)


async def _attempt(
    factory: async_sessionmaker[AsyncSession],
    token: SecretStr | None,
    secret: SecretBytes,
    old_password: SecretStr | None,
    new_password: SecretStr | None,
) -> PasswordOutcome:
    target = None
    try:
        identity = await authenticate(factory, token, secret, Action.CHANGE_PASSWORD)
        target = identity.user_id
        async with factory() as reader:
            snapshot = await store.read_user(reader, target, lock=False)
        if (
            snapshot is None
            or snapshot.status != "active"
            or snapshot.auth_version != identity.auth_version
            or snapshot.must_change_password != identity.must_change_password
        ):
            raise AccessError("AUTH_TOKEN_REVOKED")
        prepared = await asyncio.to_thread(_prepare, snapshot, old_password, new_password)
    except AccessError as exc:
        outcome = _auth_failure(exc)
        await _record_failure(factory, target, outcome)
        return outcome
    except Exception:
        await _record_failure(factory, target, PasswordOutcome.UNAVAILABLE)
        raise

    async with factory() as session, session.begin():
        try:
            outcome = await _apply(session, identity, token, secret, snapshot, prepared)
            # 输入拒绝也是需要持久化的结果。正常退出事务之后再向上层返回错误。
            await record_password_change(session, user_id=target, outcome=outcome)
        except AuditWriteError:
            raise
        except Exception:
            await session.rollback()
            await _record_failure(factory, target, PasswordOutcome.UNAVAILABLE)
            raise
    return outcome


async def change_password(
    factory: async_sessionmaker[AsyncSession],
    *,
    token: SecretStr | None,
    secret: SecretBytes,
    old_password: SecretStr | None,
    new_password: SecretStr | None,
) -> None:
    """用户编号只来自认证令牌。成功不返回密码、哈希或新凭证。"""
    try:
        outcome = await _attempt(factory, token, secret, old_password, new_password)
    except Exception:
        outcome = PasswordOutcome.UNAVAILABLE
    if outcome is PasswordOutcome.UNAVAILABLE:
        with suppress(Exception):
            log = get_logger()
            if log.is_enabled_for(logging.ERROR):
                await log.aerror("password_change_unavailable")
            else:
                await log.acritical("password_change_unavailable")
    if outcome is not PasswordOutcome.CHANGED:
        raise PasswordChangeError(outcome.value)
