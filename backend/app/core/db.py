"""数据库访问基础设施（P0 仅引擎与会话，不含任何业务表）。

约定（docs/DATA_MODEL.md §1）：
- 时间统一 timestamptz + UTC；
- 主键 UUID（`gen_random_uuid()`，PostgreSQL 13+ 内置）；
- 连接池参数来自配置，不硬编码。
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def init_engine(settings: Settings) -> AsyncEngine:
    """创建（或复用）全局引擎。进程启动时调用；测试可传自定义 settings。"""
    global _engine, _session_factory
    if _engine is None:
        _engine = create_async_engine(
            settings.database_url,
            echo=settings.db_echo,
            # 用户名等查询参数也不能出现在 SQL 输出或驱动异常中。
            hide_parameters=True,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_pool_max_overflow,
            pool_pre_ping=True,
        )
        # 创建引擎时尚未连接。无密码仍可运行离线检查，但不能让驱动回退到个人密码文件。
        if not _engine.url.password:
            event.listen(_engine.sync_engine, "do_connect", _reject_missing_password)
        _session_factory = async_sessionmaker(_engine, expire_on_commit=False, class_=AsyncSession)
    return _engine


def _reject_missing_password(*_args: object) -> None:
    raise RuntimeError("缺少应用数据库密码")


def get_engine() -> AsyncEngine:
    if _engine is None:
        raise RuntimeError("数据库引擎未初始化：请先调用 init_engine()")
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    if _session_factory is None:
        raise RuntimeError("会话工厂未初始化：请先调用 init_engine()")
    return _session_factory


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI 依赖：每个请求一个会话，异常时回滚，结束必关闭。"""
    async with get_session_factory()() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def dispose_engine() -> None:
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _session_factory = None


async def check_database() -> tuple[bool, str]:
    """执行 `SELECT 1`。失败只返回固定状态，避免暴露驱动和连接信息。"""
    try:
        engine = get_engine()
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True, "ok"
    except Exception:
        return False, "unavailable"
