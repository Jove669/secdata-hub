"""P1-02 首个平台管理员。只能从受控离线入口调用。"""

import asyncio
from enum import Enum

from argon2 import PasswordHasher
from argon2.profiles import RFC_9106_LOW_MEMORY
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.repositories import bootstrap as store
from app.repositories.role_seed import acquire_seed_lock, read_catalog
from app.services.role_seed import SeedBusy, expected_catalog

_HASHER = PasswordHasher.from_parameters(RFC_9106_LOW_MEMORY)


class BootstrapResult(Enum):
    CREATED = "created"
    UNCHANGED = "unchanged"
    REFUSED = "refused"


class BootstrapError(RuntimeError):
    """只能报告未确认，不对外暴露原始数据库异常。"""


class _RolledBack(Exception):
    """事务体内的数据库异常，且已明确完成回滚。"""


def validate_credentials(username: str, password: SecretStr) -> None:
    # 首建专用策略，不修改口令（例如 strip 会造成输入与实际保存的口令不同）。
    value = password.get_secret_value()
    classes = sum(
        any(check(c) for c in value)
        for check in (
            str.islower,
            str.isupper,
            str.isdecimal,
            lambda c: not c.isalnum() and not c.isspace(),
        )
    )
    if (
        not 1 <= len(username) <= 64
        or not username.isprintable()
        or any(c.isspace() for c in username)
        or not 15 <= len(value) <= 128
        or not value.isprintable()
        or classes < 3
        or value.casefold() == username.casefold()
    ):
        raise ValueError("首建凭证不符合要求")


async def _attempt(session: AsyncSession, username: str, digest: str) -> BootstrapResult:
    if not await acquire_seed_lock(session):
        raise SeedBusy
    if await read_catalog(session) != expected_catalog():
        await store.append_audit(session, user_id=None, reason="CATALOG_CONFLICT")
        return BootstrapResult.REFUSED

    role_id = await store.platform_id(session)
    users, links, successes = await store.existing_state(session)
    if users or links or successes:
        # 重跑只确认同一笔初始化的状态，不能拿新口令重置旧账号。
        if len(users) == 1:
            user = users[0]
            if (
                user.username == username
                and user.is_platform_admin
                and user.must_change_password
                and user.status == "active"
                and user.deleted_at is None
                and user.auth_version == 1
                and user.failed_login_count == 0
                and user.last_login_at is None
                and links == [(user.id, role_id)]
                and successes == [user.id]
            ):
                return BootstrapResult.UNCHANGED
        await store.append_audit(session, user_id=None, reason="BOOTSTRAP_CLOSED")
        return BootstrapResult.REFUSED

    user_id = await store.create_admin(session, username, digest)
    await store.bind_admin(session, user_id, role_id)
    await store.append_audit(session, user_id=user_id, reason=None)
    return BootstrapResult.CREATED


async def bootstrap_admin(
    factory: async_sessionmaker[AsyncSession], username: str, password: SecretStr
) -> BootstrapResult:
    validate_credentials(username, password)
    # 哈希开销放在线程里，且在取得数据库锁之前完成。每次由库生成独立随机盐。
    digest = await asyncio.to_thread(_HASHER.hash, password.get_secret_value())
    try:
        # 分开管理两个上下文，提交确认抛错时外层会话仍能释放连接。
        async with factory() as session, session.begin():
            try:
                result = await _attempt(session, username, digest)
            except SQLAlchemyError:
                await session.rollback()
                raise _RolledBack from None
        return result
    except _RolledBack:
        # 仅在确认回滚后另开事务留证。提交时断线可能已经成功，不能补写失败。
        try:
            async with factory() as audit, audit.begin():
                await audit.execute(text("SET LOCAL search_path = pg_catalog, public, pg_temp"))
                await store.append_audit(audit, user_id=None, reason="BOOTSTRAP_ROLLED_BACK")
        except SQLAlchemyError:
            raise BootstrapError("初始化和失败审计未确认") from None
        raise BootstrapError("初始化已回滚") from None
    except SQLAlchemyError:
        raise BootstrapError("初始化结果未确认") from None
