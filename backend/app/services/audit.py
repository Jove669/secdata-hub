"""登录审计。上层负责认证、核实目标和决定事务结果。"""

from enum import Enum
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.audit import insert_account_lock, insert_login, lookup_username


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
