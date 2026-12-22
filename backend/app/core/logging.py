"""结构化日志配置（docs/ARCHITECTURE.md §8.2）。

当前登记四个进程的启停、未实现提示及管理 API 服务端错误。
新增操作时必须先确定允许字段和可信来源，再补两种输出的测试。
"""

from __future__ import annotations

import json
import logging
import re
import sys
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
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


_REQUEST_ID = re.compile(
    r"req-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*"
    r"|[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}"
)
_OPERATIONS = {
    "backend": {
        "backend_started",
        "backend_stopped",
        "api_internal_error",
        "api_response_interrupted",
    },
    **{
        service: {f"{service}_started", f"{service}_not_implemented", f"{service}_exited"}
        for service in ("collector", "processor", "dispatcher")
    },
}


def valid_request_id(value: object) -> bool:
    """入口和日志使用同一条规则，拒绝带自定义行为的字符串子类。"""
    return type(value) is str and len(value) <= 64 and _REQUEST_ID.fullmatch(value) is not None


def _current_trace_id() -> str | None:
    value = trace_id_ctx.get()
    if type(value) is str and len(value) == 36:
        try:
            parsed = uuid.UUID(value)
        except ValueError:
            return None
        if parsed.version == 4 and str(parsed) == value:
            return value
    return None


def _add_request_id(_logger: Any, _method: str, event_dict: dict[str, Any]) -> dict[str, Any]:
    # 即使调用方或 structlog 绑定了同名字段，也只采用当前上下文。
    event_dict.pop("request_id", None)
    event_dict.pop("trace_id", None)
    # 先保存已校验的追踪编号，即使请求编号处理失败也能用于排障。
    if trace := _current_trace_id():
        event_dict["trace_id"] = trace
    rid = request_id_ctx.get()
    if valid_request_id(rid):
        event_dict["request_id"] = rid
    return event_dict


def _safe_record(service: str, level: str, fields: dict[str, Any]) -> dict[str, str]:
    operation = fields.get("event")
    # 先检查类型再查集合，避免对未知对象执行哈希、比较或字符串转换。
    if type(operation) is not str or operation not in _OPERATIONS[service]:
        raise ValueError("unregistered log operation")
    if "positional_args" in fields:
        raise ValueError("log format arguments are not allowed")
    # 从空白记录开始选字段。异常、堆栈和嵌套对象都不会交给渲染器。
    return {
        "timestamp": datetime.now(UTC).isoformat(),
        "level": level,
        "service": service,
        "operation": operation,
    }


def configure_logging(level: str = "INFO", fmt: str = "console", service: str = "backend") -> None:
    """在进程启动时调用一次。重复调用会重建配置（测试里可安全重入）。"""

    if type(service) is not str or service not in _OPERATIONS:
        raise ValueError("unknown logging service")
    levels = logging.getLevelNamesMapping()
    if type(level) is not str or level.upper() not in levels:
        raise ValueError("unknown logging level")
    threshold = levels[level.upper()]
    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=threshold)

    renderer: Any
    if fmt == "json":
        renderer = structlog.processors.JSONRenderer(ensure_ascii=False)
    else:
        renderer = structlog.dev.ConsoleRenderer(colors=sys.stdout.isatty())

    def render(logger: Any, method: str, fields: dict[str, Any]) -> str:
        severity = "error" if method == "exception" else method
        if levels[severity.upper()] < threshold:
            raise structlog.DropEvent
        # 编号单独保存，不能让渲染器对记录的修改污染备用输出。
        ids: dict[str, str] = {}
        try:
            _add_request_id(logger, method, ids)
            record = _safe_record(service, severity, fields)
            record.update(ids)
            # 根据已登记操作补入固定值，不采信调用方提供的状态码和错误码。
            if record["operation"] == "api_internal_error":
                record.update(status_code=500, error_code="INTERNAL_ERROR")
            return renderer(logger, method, record)
        except Exception:
            # 过滤或渲染失败只写一次固定记录，不能重用原数据或再次调用失败的渲染器。
            fallback = {
                "timestamp": datetime.now(UTC).isoformat(),
                "level": severity,
                "service": service,
                "operation": "log_sanitization_failed",
            }
            # 读取追踪编号本身也可能失败。不要在这里重试或取用原始参数。
            if trace := ids.get("trace_id"):
                fallback["trace_id"] = trace
            return json.dumps(fallback)

    class EventLogger(structlog.stdlib.BoundLogger):
        # PrintLogger 只负责输出，不提供标准库的级别查询。沿用同一份阈值和原有别名。
        def get_effective_level(self) -> int:
            return threshold

        def is_enabled_for(self, level: int) -> bool:
            return level >= threshold

        getEffectiveLevel = get_effective_level
        isEnabledFor = is_enabled_for
        msg = structlog.stdlib.BoundLogger.info
        amsg = structlog.stdlib.BoundLogger.ainfo
        awarn = structlog.stdlib.BoundLogger.awarning

    structlog.configure(
        processors=[render],
        # 将位置参数保留到过滤阶段。默认包装器会提前执行 % 拼接，暴露原值或抛错。
        wrapper_class=EventLogger,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=False,
    )


def get_logger(name: str | None = None) -> Any:
    return structlog.get_logger(name)
