"""FastAPI 应用入口。

启动：`uvicorn app.main:app --reload`（在 backend/ 目录，或安装后任意目录）。
P0 只挂载运维探针与空的 /api/v1 聚合器；不含任何业务端点。
"""

from __future__ import annotations

import re
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.datastructures import Headers
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.health import router as ops_router
from app.api.v1 import api_v1_router
from app.core.config import get_settings
from app.core.db import dispose_engine, init_engine
from app.core.logging import configure_logging, get_logger, trace_context
from app.core.redis_client import dispose_redis, init_redis

log = get_logger(__name__)

_REQUEST_ID = re.compile(
    r"req-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*"
    r"|[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}"
)


def _resolve_request_id(request: Request) -> str:
    """只接受单一合法值。重复、超长和格式错误一律整体替换。"""
    values = request.headers.getlist("X-Request-Id")
    if len(values) == 1 and len(values[0]) <= 64 and _REQUEST_ID.fullmatch(values[0]):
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
    init_engine(settings)
    init_redis(settings)
    log.info(
        "backend_started",
        env=settings.app_env,
        version=__version__,
        host=settings.api_host,
        port=settings.api_port,
    )
    try:
        yield
    finally:
        await dispose_redis()
        await dispose_engine()
        log.info("backend_stopped")


class _TracedFastAPI(FastAPI):
    """在框架异常处理和响应发送外层绑定编号，直到整个 HTTP 调用结束。"""

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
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


app = create_app()
