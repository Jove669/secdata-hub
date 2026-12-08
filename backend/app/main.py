"""FastAPI 应用入口。

启动：`uvicorn app.main:app --reload`（在 backend/ 目录，或安装后任意目录）。
P0 只挂载运维探针与空的 /api/v1 聚合器；不含任何业务端点。
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.health import router as ops_router
from app.api.v1 import api_v1_router
from app.core.config import get_settings
from app.core.db import dispose_engine, init_engine
from app.core.logging import configure_logging, get_logger, request_id_ctx
from app.core.redis_client import dispose_redis, init_redis

log = get_logger(__name__)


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


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        description="SecData Hub 管理 API（P0 工程骨架，业务端点见 docs/API_SPEC.md）",
        docs_url="/docs" if not settings.is_prod else None,
        redoc_url=None,
        openapi_url="/openapi.json" if not settings.is_prod else None,
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next: Any) -> Response:
        """为每个请求生成/透传 X-Request-Id，并绑定到日志上下文。"""
        rid = request.headers.get("X-Request-Id") or str(uuid.uuid4())
        token = request_id_ctx.set(rid)
        try:
            response: Response = await call_next(request)
        finally:
            request_id_ctx.reset(token)
        response.headers["X-Request-Id"] = rid
        return response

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
