"""凭证判定与安全状态提交。普通登录在同一事务内创建刷新记录。"""

import asyncio
import logging
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from argon2.profiles import RFC_9106_LOW_MEMORY
from pydantic import SecretBytes, SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.logging import get_logger
from app.repositories import login as store
from app.services.access import Identity, issue_access
from app.services.audit import AuditWriteError, LoginOutcome, record_account_lock, record_login
from app.services.refresh import issue_initial_refresh

_HASHER = PasswordHasher.from_parameters(RFC_9106_LOW_MEMORY)


@dataclass(frozen=True)
class Verified:
    """仅供服务内部使用。签发接入时须在同一用户锁下完成写入。"""

    user_id: UUID
    auth_version: int
    must_change_password: bool


@dataclass(frozen=True)
class SignedIn(Verified):
    """供后续登录响应使用。禁止把凭证放进日志或异常。"""

    access_token: SecretStr = field(repr=False)
    refresh_token: SecretStr | None = field(repr=False)


class LoginUnavailable(RuntimeError):
    """依赖故障或提交结果不明，外层只能报告 503。"""


def _verify(account: store.Account | None, password: SecretStr) -> bool:
    value = password.get_secret_value()
    if account is None:
        # 缺失和软删除账号也做一次相同开销的计算，结果直接丢弃。
        _HASHER.hash(value)
        return False
    # 仅接受当前首建使用的 Argon2id 参数，损坏或异常开销均不能算成用户输错。
    if _HASHER.check_needs_rehash(account.password_hash):
        raise LoginUnavailable
    try:
        return _HASHER.verify(account.password_hash, value)
    except VerifyMismatchError:
        return False


async def _decide(
    session: AsyncSession, current: store.Account, snapshot: store.Account, matched: bool
) -> LoginOutcome:
    # 并发第五次错误会同时更改状态和版本。等锁者必须优先识别已锁定。
    if current.status != "active":
        return LoginOutcome.ACCOUNT_LOCKED
    if (
        current.auth_version != snapshot.auth_version
        or current.password_hash != snapshot.password_hash
    ):
        # 核验期间发生重置，旧结果既不能放行，也不能算作新密码的一次错误。
        return LoginOutcome.INVALID_CREDENTIALS

    now = datetime.now(UTC)
    if matched:
        await store.save_success(session, current.id, now)
        return LoginOutcome.SUCCESS

    count = current.failed_login_count + 1
    locked_at = now if count == 5 else None
    await store.save_failure(session, current.id, count, locked_at)
    if locked_at is not None:
        await store.revoke_on_lock(session, current.id, locked_at)
        await record_account_lock(session, current.id)
    return LoginOutcome.INVALID_CREDENTIALS


async def _attempt(
    factory: async_sessionmaker[AsyncSession],
    username: str,
    password: SecretStr,
    secret: SecretBytes | None,
) -> Verified | LoginOutcome:
    async with factory() as reader:
        snapshot = await store.read_account(reader, username)
    # 计算期间不占数据库连接或用户锁，也不阻塞事件循环。
    try:
        matched = await asyncio.to_thread(_verify, snapshot, password)
    except Exception:
        # 核验器故障时没有业务写入，能连接时仍须留下脱敏的失败记录。
        async with factory() as audit, audit.begin():
            await record_login(
                audit, outcome=LoginOutcome.UNAVAILABLE, user_id=snapshot.id if snapshot else None
            )
        raise
    target = None
    async with factory() as session, session.begin():
        try:
            current = None
            if snapshot is not None:
                current = await store.read_account(session, username, lock_id=snapshot.id)
            if current is None or snapshot is None:
                outcome = LoginOutcome.INVALID_CREDENTIALS
            else:
                target = current.id
                outcome = await _decide(session, current, snapshot, matched)
            result: Verified | LoginOutcome = outcome
            if outcome is LoginOutcome.SUCCESS and current is not None:
                # 在用户行锁内使用刚复核的状态签发。签发失败时登录时间与计数也须回滚。
                args = (current.id, current.auth_version, current.must_change_password)
                if secret is None:
                    result = Verified(*args)
                else:
                    token = issue_access(Identity(*args), secret)
                    # 受限登录绝不产生刷新凭证。普通登录的首行必须和登录审计一起提交。
                    refresh = None
                    if not current.must_change_password:
                        refresh = await issue_initial_refresh(session, current.id)
                    result = SignedIn(*args, token, refresh)
            # 错密是已经判定的结果。这里抛异常会让计数和失败审计一起消失。
            await record_login(session, outcome=outcome, user_id=target)
        except AuditWriteError:
            raise
        except Exception:
            # 只在事务体内且确认回滚后补记。退出上下文时的提交异常绝不走此分支。
            await session.rollback()
            async with factory() as audit, audit.begin():
                await record_login(audit, outcome=LoginOutcome.UNAVAILABLE, user_id=target)
            raise

    # 不能提前返回。提交确认失败时不得将构造好的令牌交给上层。
    return result


async def _login(
    factory: async_sessionmaker[AsyncSession],
    username: str,
    password: SecretStr,
    secret: SecretBytes | None,
) -> Verified | LoginOutcome:
    try:
        result = await _attempt(factory, username, password, secret)
    except Exception:
        # 只告警固定事件，不把 SQL 参数、凭证或异常原文传给日志和调用方。
        with suppress(Exception):
            log = get_logger()
            if log.is_enabled_for(logging.ERROR):
                await log.aerror("login_unavailable")
            else:
                await log.acritical("login_unavailable")
        raise LoginUnavailable("登录服务不可用") from None
    # 普通日志故障不能改变已经提交的判定。取消仍向上传播。
    with suppress(Exception):
        await get_logger().ainfo("login_processed")
    return result


async def login(
    factory: async_sessionmaker[AsyncSession], username: str, password: SecretStr
) -> Verified | LoginOutcome:
    """保留 P1-03 的纯凭证判定，不签发访问令牌。"""
    return await _login(factory, username, password, None)


async def login_with_access(
    factory: async_sessionmaker[AsyncSession],
    username: str,
    password: SecretStr,
    *,
    secret: SecretBytes,
) -> SignedIn | LoginOutcome:
    if not isinstance(secret, SecretBytes):
        raise LoginUnavailable("登录服务不可用")
    result = await _login(factory, username, password, secret)
    if isinstance(result, (SignedIn, LoginOutcome)):
        return result
    raise LoginUnavailable("登录服务不可用")
