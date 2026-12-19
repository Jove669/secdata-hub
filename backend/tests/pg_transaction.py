"""模式 A：每例独占一个外层事务，每个 FastAPI 请求使用自己的保存点。"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

import pytest
from fastapi import FastAPI
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    AsyncSession,
    AsyncTransaction,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.core.db import get_session
from tests.pg_identity import guard_pool
from tests.pg_sandbox import Sandbox


class IsolationError(RuntimeError):
    """不能再将本次分配的库交给其他用例。"""


@dataclass
class ModeADatabase:
    """停用状态随模块级数据库分配保留，不随每例引擎的销毁而重置。"""

    sandbox: Sandbox
    disabled: bool = field(default=False, init=False)

    def require_available(self) -> None:
        if self.disabled:
            raise IsolationError("模式 A 测试库已停用")

    @asynccontextmanager
    async def engine(self) -> AsyncIterator[AsyncEngine]:
        self.require_available()
        engine = create_async_engine(self.sandbox.url("qa_app"), poolclass=NullPool)
        guard_pool(engine, self.sandbox.target, "qa_app", purpose="application")

        # 即使旧引擎仍存在，NullPool 每次取连接也必须经过这里。
        @event.listens_for(engine.sync_engine, "do_connect")
        def check_available(dialect, conn_rec, cargs, cparams):
            self.require_available()

        try:
            yield engine
        finally:
            await engine.dispose()

    async def verify_rollback(self, writer: AsyncConnection, outer: AsyncTransaction) -> None:
        try:
            if writer.invalidated or not outer.is_active or writer.get_transaction() is not outer:
                raise IsolationError("测试外层事务已失效，无法确认回滚")
            await outer.rollback()
            async with writer.engine.connect() as observer:
                # 尚未提交的 INSERT 对观察者不可见，但会持有表级写锁。
                pending = await observer.scalar(
                    text("""
                    SELECT EXISTS (
                        SELECT FROM pg_catalog.pg_locks
                        WHERE database = (SELECT oid FROM pg_catalog.pg_database
                                          WHERE datname = current_database())
                          AND locktype = 'relation' AND relation = 'public.sample'::regclass
                          AND mode = 'RowExclusiveLock'
                    )
                """)
                )
                if pending:
                    raise IsolationError("外层回滚后仍有其他写事务")
                # 单独查询已提交数据，覆盖其他连接在检查写锁之前提交的情况。
                markers = await observer.scalars(text("SELECT marker FROM sample ORDER BY marker"))
                if markers.all() != [0]:
                    raise IsolationError("外层回滚后测试基线已改变")
        except BaseException:
            # 断连、取消或复查失败均不能证明隔离仍然有效。保留原始异常。
            self.disabled = True
            raise


@asynccontextmanager
async def rollback_case(app: FastAPI, database: ModeADatabase) -> AsyncIterator[AsyncConnection]:
    """仅供同一用例内的串行请求。"""
    async with database.engine() as engine, engine.connect() as connection:
        outer = await connection.begin()

        async def request_session() -> AsyncIterator[AsyncSession]:
            async with AsyncSession(
                bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
            ) as session:
                yield session

        # 保留进入前的覆盖项，即使请求或回滚失败也恢复。
        with pytest.MonkeyPatch.context() as patch:
            patch.setitem(app.dependency_overrides, get_session, request_session)
            try:
                yield connection
            finally:
                await database.verify_rollback(connection, outer)
