"""运维探针：/healthz（存活）与 /readyz（就绪）。

语义区分（docs/ARCHITECTURE.md §10）：
- `/healthz`：进程活着就返回 200，**不查任何外部依赖**。用于容器 liveness。
- `/readyz`：检查 PostgreSQL 与 Redis，任一不可用返回 503。用于容器 readiness 与负载接入。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Response, status

from app import __version__
from app.core.config import get_settings
from app.core.db import check_database
from app.core.redis_client import check_redis

router = APIRouter(tags=["ops"])


@router.get("/healthz", summary="存活探针")
async def healthz() -> dict[str, Any]:
    settings = get_settings()
    return {
        "status": "ok",
        "service": "backend",
        "version": __version__,
        "env": settings.app_env,
    }


@router.get("/readyz", summary="就绪探针（检查 PG + Redis）")
async def readyz(response: Response) -> dict[str, Any]:
    # 公开响应只根据检查结果生成，不能透传驱动或内部诊断文本。
    db_ok, _ = await check_database()
    redis_ok, _ = await check_redis()

    ready = db_ok and redis_ok
    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return {
        "status": "ready" if ready else "not_ready",
        "dependencies": {
            "postgres": {"ok": db_ok, "detail": "ok" if db_ok else "unavailable"},
            "redis": {"ok": redis_ok, "detail": "ok" if redis_ok else "unavailable"},
        },
    }
