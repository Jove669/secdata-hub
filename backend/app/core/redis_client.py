"""Redis 客户端与探活（P0 仅用于 /readyz；消息队列用法见 P3/P5）。"""

from __future__ import annotations

import redis.asyncio as redis

from app.core.config import Settings

_client: redis.Redis | None = None


def init_redis(settings: Settings) -> redis.Redis:
    global _client
    if _client is None:
        _client = redis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=2,
            socket_timeout=2,
            health_check_interval=30,
        )
    return _client


def get_redis() -> redis.Redis:
    if _client is None:
        raise RuntimeError("Redis 客户端未初始化：请先调用 init_redis()")
    return _client


async def dispose_redis() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
    _client = None


async def check_redis() -> tuple[bool, str]:
    """就绪探针：PING。返回 (是否可用, 说明)。不抛异常。"""
    try:
        client = get_redis()
        await client.ping()
        return True, "ok"
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"
