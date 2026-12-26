"""FastAPI 应用入口。

启动：`uvicorn app.main:app --reload`（在 backend/ 目录，或安装后任意目录）。
P0 只挂载运维探针与空的 /api/v1 聚合器；不含任何业务端点。
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.datastructures import Headers
from fastapi.exceptions import RequestValidationError, StarletteHTTPException
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.errors import ApiErrorMiddleware, http_error, validation_error
from app.api.health import router as ops_router
from app.api.v1 import api_v1_router
from app.core.config import get_settings
from app.core.db import dispose_engine, init_engine
from app.core.logging import (
    configure_logging,
    log_backend_lifecycle,
    protect_uvicorn,
    response_context,
    trace_context,
    valid_request_id,
)
from app.core.redis_client import dispose_redis, init_redis
from app.core.startup import startup_settings


def _resolve_request_id(request: Request) -> str:
    """只接受单一合法值。重复、超长和格式错误一律整体替换。"""
    values = request.headers.getlist("X-Request-Id")
    if len(values) == 1 and valid_request_id(values[0]):
        return values[0]

    rid = str(uuid.uuid4())
    # 原地更新，让当前请求缓存的 Headers 与下游路由都只看到新编号。
    headers = request.headers.mutablecopy()
    headers["X-Request-Id"] = rid
    request.scope["headers"][:] = headers.raw
    return rid


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format, service="backend")
    try:
        init_engine(settings)
        init_redis(settings)
        await log_backend_lifecycle("backend_started")
        yield
    finally:
        # Redis 初始化或关闭失败时，已创建的引擎仍需回收。
        try:
            await dispose_redis()
        finally:
            await dispose_engine()
    await log_backend_lifecycle("backend_stopped")


async def _send_lifespan(send: Any, message: dict[str, Any]) -> None:
    # Starlette 已把异常堆栈写进消息，Uvicorn 会原样打印。只保留失败信号和固定原因。
    kind = message["type"]
    if kind == "lifespan.startup.failed":
        message = {"type": kind, "message": "backend: startup_failed"}
    elif kind == "lifespan.shutdown.failed":
        message = {"type": kind, "message": "backend: shutdown_failed"}
    await send(message)


class _TracedFastAPI(FastAPI):
    """在框架异常处理和响应发送外层绑定编号，直到整个 HTTP 调用结束。"""

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] == "lifespan":
            await super().__call__(scope, receive, lambda message: _send_lifespan(send, message))
            return
        if scope["type"] != "http":
            await super().__call__(scope, receive, send)
            return

        rid = _resolve_request_id(Request(scope))

        async def send_with_id(message: dict[str, Any]) -> None:
            # 响应头只在开始发送时写一次，后续正文可能分多次发送。
            if message["type"] == "http.response.start":
                headers = Headers(raw=message.get("headers", [])).mutablecopy()
                headers["X-Request-Id"] = rid
                message = {**message, "headers": headers.raw}
                # Uvicorn 在发送响应头时记访问日志。只在这次调用里提供可信结果。
                route = getattr(scope.get("route"), "path", None)
                with response_context(route, message["status"]):
                    await send(message)
                return
            await send(message)

        # 路由返回时正文可能还没发完，等整个调用结束或中断后再恢复编号。
        with trace_context(rid):
            await super().__call__(scope, receive, send_with_id)


def create_app() -> FastAPI:
    settings = get_settings()

    app = _TracedFastAPI(
        title=settings.app_name,
        version=__version__,
        description="SecData Hub 管理 API（P0 工程骨架，业务端点见 docs/API_SPEC.md）",
        docs_url="/docs" if not settings.is_prod else None,
        redoc_url=None,
        openapi_url="/openapi.json" if not settings.is_prod else None,
        lifespan=lifespan,
    )

    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(StarletteHTTPException, http_error)
    # 后注册的中间件在外层。允许跨域的前端也需要读到 500 和请求编号。
    app.add_middleware(ApiErrorMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-Id"],
    )

    app.include_router(ops_router)  # /healthz /readyz
    app.include_router(api_v1_router)  # /api/v1（P0 为空）

    return app


# Uvicorn 导入模块时就会读取配置，此时还没有进入 lifespan。
with startup_settings("backend"):
    # 先保护服务器自己的日志，正常启动后再切换到完整的应用日志配置。
    protect_uvicorn()
    app = create_app()
