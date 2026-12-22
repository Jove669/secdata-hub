"""结构化日志配置。

要求（docs/ARCHITECTURE.md §8.2）：
- 字段固定：timestamp / level / service / trace_id / tenant_id /
  device_id / operation / error_code。
- 禁止记录密码、Token、下游密钥、完整日志正文。
- 本地用可读 console，生产用 json（便于采集）。
"""

from __future__ import annotations

import logging
import sys
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

import structlog

request_id_ctx: ContextVar[str | None] = ContextVar("request_id", default=None)
trace_id_ctx: ContextVar[str | None] = ContextVar("trace_id", default=None)


@contextmanager
def trace_context(request_id: str | None = None) -> Iterator[None]:
    """请求传入已校验编号。独立后台工作不传编号，另起一次追踪。"""
    trace_id = str(uuid.uuid4())
    # set 返回用于恢复旧值的 token。嵌套调用退出时，直接设为 None 会丢掉外层编号。
    request_token = request_id_ctx.set(request_id)
    trace_token = trace_id_ctx.set(trace_id)
    try:
        yield
    finally:
        trace_id_ctx.reset(trace_token)
        request_id_ctx.reset(request_token)


def _add_request_id(_logger: Any, _method: str, event_dict: dict[str, Any]) -> dict[str, Any]:
    # 即使调用方或 structlog 绑定了同名字段，也只采用当前上下文。
    for key, value in (("request_id", request_id_ctx.get()), ("trace_id", trace_id_ctx.get())):
        if value is None:
            event_dict.pop(key, None)
        else:
            event_dict[key] = value
    return event_dict


def configure_logging(level: str = "INFO", fmt: str = "console", service: str = "backend") -> None:
    """在进程启动时调用一次。重复调用会重建配置（测试里可安全重入）。"""

    logging.basicConfig(
        format="%(message)s", stream=sys.stdout, level=getattr(logging, level.upper())
    )

    shared_processors: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        _add_request_id,
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    renderer: Any
    if fmt == "json":
        renderer = structlog.processors.JSONRenderer(ensure_ascii=False)
    else:
        renderer = structlog.dev.ConsoleRenderer(colors=sys.stdout.isatty())

    structlog.configure(
        processors=[*shared_processors, renderer],
        wrapper_class=structlog.make_filtering_bound_logger(getattr(logging, level.upper())),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )

    structlog.contextvars.bind_contextvars(service=service)


def get_logger(name: str | None = None) -> Any:
    return structlog.get_logger(name)
