"""当前登录退出。只有经服务端核验的身份可以写作操作人。"""

from datetime import UTC, datetime
from ipaddress import IPv4Address, IPv6Address

from pydantic import SecretBytes, SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.repositories.refresh import (
    Owner,
    Record,
    lock_owner,
    lock_record,
    revoke_current,
    revoke_family,
)
from app.services.access import AccessError, Action, Identity, authenticate
from app.services.audit import (
    AuditWriteError,
    LogoutOutcome,
    check_peer,
    record_logout,
    record_replay,
)
from app.services.refresh import alert, refresh_digest


class LogoutError(Exception):
    """仅向调用方提供固定错误码，不泄露凭证是否存在。"""


async def _bearer_identity(
    factory: async_sessionmaker[AsyncSession], bearer: SecretStr, secret: SecretBytes
) -> Identity | None:
    # authenticate 自行借连接，必须在开启退出事务前调用。
    try:
        return await authenticate(factory, bearer, secret, Action.LOGOUT_WITHOUT_COOKIE)
    except AccessError as exc:
        if exc.args in (("AUTH_TOKEN_EXPIRED",), ("AUTH_TOKEN_REVOKED",)):
            return None
        # 认证依赖故障不能冒充匿名退出成功。
        raise


async def _bearer_logout(session: AsyncSession, identity: Identity | None) -> LogoutOutcome:
    if identity is None:
        return LogoutOutcome.UNCHANGED
    # 等锁时可能发生禁用或改密。复核身份只用于审计，绝不按用户编号撤销 refresh。
    owner = await lock_owner(session, identity.user_id)
    if (
        owner is None
        or owner.deleted_at is not None
        or owner.status != "active"
        or owner.auth_version != identity.auth_version
        or owner.must_change_password != identity.must_change_password
    ):
        return LogoutOutcome.UNCHANGED
    return LogoutOutcome.BEARER


async def _cookie_logout(
    session: AsyncSession,
    owner: Owner,
    current: Record,
    peer_ip: IPv4Address | IPv6Address,
    user_agent: str | None,
) -> LogoutOutcome:
    now = datetime.now(UTC)
    # 刷新可能抢先提交。此时旧值已轮转，仅忽略它会留下刚签发的有效后继。
    if current.revoked_reason == "rotated":
        await revoke_family(session, current, now)
        await record_replay(
            session,
            user_id=owner.id,
            family_id=current.family_id,
            peer_ip=peer_ip,
            user_agent=user_agent,
        )
        return LogoutOutcome.REPLAY
    if (
        current.revoked_at is not None
        or current.revoked_reason is not None
        or current.replaced_by_id is not None
        or current.expires_at <= now
        or owner.status != "active"
        or owner.deleted_at is not None
        or owner.must_change_password
    ):
        return LogoutOutcome.UNCHANGED
    await revoke_current(session, current, now)
    return LogoutOutcome.CURRENT


async def logout(
    factory: async_sessionmaker[AsyncSession],
    *,
    cookie: SecretStr | None,
    bearer: SecretStr | None,
    secret: SecretBytes,
    peer_ip: IPv4Address | IPv6Address,
    user_agent: str | None,
    origin_valid: bool = False,
    csrf_valid: bool = False,
) -> None:
    """只接受服务端入口的检查结果。None 表示未携带，空 Cookie 仍算携带。"""
    target = None
    try:
        identity = None
        if cookie is None and bearer is not None:
            try:
                identity = await _bearer_identity(factory, bearer, secret)
            except AccessError:
                # 尚未启动退出事务。签验配置等故障下，审计库仍可能可用。
                async with factory() as audit, audit.begin():
                    await record_logout(audit, outcome=LogoutOutcome.UNAVAILABLE, user_id=None)
                raise
        async with factory() as session, session.begin():
            try:
                if cookie is not None:
                    # 有 Cookie 就必须通过两项检查，不得因空值、无效或另带 Bearer 而降级。
                    if origin_valid is not True or csrf_valid is not True:
                        outcome = LogoutOutcome.CSRF
                    else:
                        check_peer(peer_ip, user_agent)
                        digest = refresh_digest(cookie)
                        pair = await lock_record(session, digest) if digest is not None else None
                        outcome = LogoutOutcome.UNCHANGED
                        if pair is not None:
                            owner, current = pair
                            target = owner.id
                            outcome = await _cookie_logout(
                                session, owner, current, peer_ip, user_agent
                            )
                elif bearer is not None:
                    outcome = await _bearer_logout(session, identity)
                    if outcome is LogoutOutcome.BEARER:
                        target = identity.user_id
                else:
                    outcome = LogoutOutcome.MISSING
                await record_logout(session, outcome=outcome, user_id=target)
            except AuditWriteError:
                raise
            except Exception:
                # 确认业务回滚后另记故障。退出上下文时的提交异常不在这里补写。
                await session.rollback()
                async with factory() as audit, audit.begin():
                    await record_logout(audit, outcome=LogoutOutcome.UNAVAILABLE, user_id=target)
                raise
    except Exception:
        await alert("logout_unavailable")
        raise LogoutError("DEPENDENCY_UNAVAILABLE") from None

    # 拒绝也要等必需审计提交。正常、重复、未知和重放退出均不返回凭证状态。
    if outcome in (LogoutOutcome.CSRF, LogoutOutcome.MISSING):
        raise LogoutError(outcome.value)
    if outcome is LogoutOutcome.REPLAY:
        await alert("refresh_replay")
