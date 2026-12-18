"""模式 A：每例独占一个外层事务，每个 FastAPI 请求使用自己的保存点。"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession

from app.core.db import get_session


@asynccontextmanager
async def rollback_case(app: FastAPI, engine: AsyncEngine) -> AsyncIterator[AsyncConnection]:
    """调用方传入已设置身份检查的测试引擎。仅供同一用例内的串行请求。"""
    async with engine.connect() as connection:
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
                if (
                    connection.invalidated
                    or not outer.is_active
                    or connection.get_transaction() is not outer
                ):
                    raise RuntimeError("测试外层事务已失效，无法确认回滚")
                await outer.rollback()
