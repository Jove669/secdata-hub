"""登录、刷新、退出与改密审计。上层负责认证、核实目标和决定事务结果。"""

from enum import Enum
from ipaddress import IPv4Address, IPv6Address
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.audit import (
    insert_account_lock,
    insert_login,
    insert_logout,
    insert_password_change,
    insert_refresh_failure,
    lookup_username,
)


class LoginOutcome(Enum):
    """仅允许内部判定的结果，不接受请求中的原因、备注或异常文本。"""

    SUCCESS = "success"
    INVALID_CREDENTIALS = "AUTH_INVALID_CREDENTIALS"
    ACCOUNT_LOCKED = "ACCOUNT_LOCKED"
    RATE_LIMITED = "RATE_LIMITED"
    UNAVAILABLE = "DEPENDENCY_UNAVAILABLE"


class AuditWriteError(RuntimeError):
    """调用者须停止受保护操作并回滚，不可改用普通日志。"""


async def record_login(
    session: AsyncSession, *, outcome: LoginOutcome, user_id: UUID | None
) -> UUID:
    """在当前事务追加一条登录结果。未知目标传 None，成功仅限已认证用户。"""
    if not session.in_transaction() or not session.is_active:
        raise AuditWriteError("登录审计需要有效事务")
    # asyncpg 返回兼容标准库的 UUID 子类，精确比较类型会误拒已查到的账号。
    if type(outcome) is not LoginOutcome or (user_id is not None and not isinstance(user_id, UUID)):
        raise AuditWriteError("登录审计参数无效")
    success = outcome is LoginOutcome.SUCCESS
    if success and user_id is None:
        raise AuditWriteError("登录成功缺少已核验用户")

    try:
        username = None
        if user_id is not None:
            username = await lookup_username(session, user_id)
            if username is None:
                raise AuditWriteError("无法核实登录审计目标")
        # 识别到目标账号不代表来人就是账号本人。拒绝时只保留目标编号。
        return await insert_login(
            session,
            actor_id=user_id if success else None,
            actor_username=username if success else None,
            resource_id=user_id,
            result="success" if success else "failure",
            detail=None if success else {"reason": outcome.value},
        )
    except SQLAlchemyError:
        # 不向调用方转发可能携带 SQL 参数的驱动异常。取消信号仍由上层处理。
        raise AuditWriteError("登录审计写入失败") from None


async def record_account_lock(session: AsyncSession, user_id: UUID) -> None:
    """系统自动锁定，不把尝试登录的人当成已认证的操作人。"""
    if not session.in_transaction() or not session.is_active or not isinstance(user_id, UUID):
        raise AuditWriteError("锁定审计需要有效事务和用户编号")
    try:
        await insert_account_lock(session, user_id)
    except SQLAlchemyError:
        raise AuditWriteError("锁定审计写入失败") from None


def _agent_category(value: str | None) -> str:
    # None 只表示入口已核实请求没有该头。任何外部文字都不能直接写入审计。
    if value is None:
        return "absent"
    if type(value) is not str:
        raise AuditWriteError("缺少可信请求上下文")
    if len(value) <= 512 and value.isascii() and value.isprintable():
        for marker, category in (
            ("Edg/", "edge"),
            ("Firefox/", "firefox"),
            ("Chrome/", "chrome"),
            ("Safari/", "safari"),
        ):
            if marker in value:
                return category
    return "other"


def check_peer(peer_ip: IPv4Address | IPv6Address, user_agent: str | None) -> None:
    # 退出入口在查 Cookie 前就检查上下文，避免只有命中重放时才因缺少来源而报错。
    if (
        type(peer_ip) not in (IPv4Address, IPv6Address)
        or (isinstance(peer_ip, IPv6Address) and peer_ip.scope_id is not None)
        or (user_agent is not None and type(user_agent) is not str)
    ):
        raise AuditWriteError("缺少可信请求上下文")


async def record_replay(
    session: AsyncSession,
    *,
    user_id: UUID,
    family_id: UUID,
    peer_ip: IPv4Address | IPv6Address,
    user_agent: str | None,
) -> None:
    if (
        not session.in_transaction()
        or not session.is_active
        or not isinstance(user_id, UUID)
        or not isinstance(family_id, UUID)
    ):
        raise AuditWriteError("重放审计缺少可信上下文")
    check_peer(peer_ip, user_agent)
    try:
        await insert_refresh_failure(
            session,
            user_id=user_id,
            family_id=family_id,
            ip=peer_ip,
            agent=_agent_category(user_agent),
        )
    except SQLAlchemyError:
        raise AuditWriteError("重放审计写入失败") from None


async def record_refresh_outage(session: AsyncSession, user_id: UUID | None) -> None:
    # 已确认业务事务回滚时单独留证，不能声称重放处置已生效。
    if not session.in_transaction() or not session.is_active:
        raise AuditWriteError("刷新故障审计需要有效事务")
    try:
        await insert_refresh_failure(session, user_id=user_id)
    except SQLAlchemyError:
        raise AuditWriteError("刷新故障审计写入失败") from None


class LogoutOutcome(Enum):
    CURRENT = "CURRENT_REVOKED"
    BEARER = "BEARER_ONLY"
    UNCHANGED = "NO_CHANGE"
    REPLAY = "REPLAY_HANDLED"
    CSRF = "CSRF_TOKEN_INVALID"
    MISSING = "AUTH_REQUIRED"
    UNAVAILABLE = "DEPENDENCY_UNAVAILABLE"


async def record_logout(
    session: AsyncSession, *, outcome: LogoutOutcome, user_id: UUID | None
) -> None:
    """只记录内部分类。重复退出可成功完成，但不能冒充本人或宣称再次撤销。"""
    if (
        not session.in_transaction()
        or not session.is_active
        or type(outcome) is not LogoutOutcome
        or (user_id is not None and not isinstance(user_id, UUID))
    ):
        raise AuditWriteError("退出审计上下文无效")
    failed = outcome in (LogoutOutcome.CSRF, LogoutOutcome.MISSING, LogoutOutcome.UNAVAILABLE)
    try:
        username = None
        if outcome in (LogoutOutcome.CURRENT, LogoutOutcome.BEARER):
            username = await lookup_username(session, user_id) if user_id is not None else None
            if username is None:
                raise AuditWriteError("退出审计缺少已核验身份")
        await insert_logout(
            session,
            user_id=user_id,
            username=username,
            result="failure" if failed else "success",
            reason=outcome.value,
        )
    except SQLAlchemyError:
        raise AuditWriteError("退出审计写入失败") from None


class PasswordOutcome(Enum):
    CHANGED = "PASSWORD_CHANGED"
    INVALID = "VALIDATION_ERROR"
    WRONG = "AUTH_INVALID_CREDENTIALS"
    MISSING = "AUTH_REQUIRED"
    REVOKED = "AUTH_TOKEN_REVOKED"
    EXPIRED = "AUTH_TOKEN_EXPIRED"
    UNAVAILABLE = "DEPENDENCY_UNAVAILABLE"


async def record_password_change(
    session: AsyncSession, *, outcome: PasswordOutcome, user_id: UUID | None
) -> None:
    if (
        not session.in_transaction()
        or not session.is_active
        or type(outcome) is not PasswordOutcome
        or (user_id is not None and not isinstance(user_id, UUID))
    ):
        raise AuditWriteError("改密审计上下文无效")
    success = outcome is PasswordOutcome.CHANGED
    try:
        # 只有锁内复核通过的请求才记录操作人。失效或不可确认的身份不从输入补齐。
        username = None
        if outcome in (PasswordOutcome.CHANGED, PasswordOutcome.INVALID, PasswordOutcome.WRONG):
            username = await lookup_username(session, user_id) if user_id is not None else None
            if username is None:
                raise AuditWriteError("无法确认改密操作人")
        await insert_password_change(
            session,
            user_id=user_id,
            username=username,
            result="success" if success else "failure",
            reason=outcome.value,
        )
    except SQLAlchemyError:
        raise AuditWriteError("改密审计写入失败") from None
