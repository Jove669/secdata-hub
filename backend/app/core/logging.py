"""结构化日志配置（docs/ARCHITECTURE.md §8.2）。

当前登记各进程启停、未实现提示、管理 API 服务端错误与标准日志类别。
新增操作时必须先确定允许字段和可信来源，再补两种输出的测试。
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import sys
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from threading import BoundedSemaphore, Lock, local
from typing import Any, Literal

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
        "login_processed",
        "login_unavailable",
        "logout_unavailable",
        "password_change_unavailable",
        "permission_unavailable",
        "refresh_replay",
        "refresh_unavailable",
        "backend_stopped",
        "api_internal_error",
        "api_response_interrupted",
        "http_response_started",
        "http_invalid_request",
        "http_server_error",
        "http_server_log",
    },
    **{
        service: {f"{service}_started", f"{service}_not_implemented", f"{service}_exited"}
        for service in ("collector", "processor", "dispatcher")
    },
}
for _names in _OPERATIONS.values():
    _names.update({"standard_log", "http_client_log"})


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


_failures = 0
_count_lock = Lock()
_write_lock = Lock()
_writer = local()
# 第三方库在事件循环内同步调用 logging。只允许有限条安全文本等待后台输出。
_pending = BoundedSemaphore(64)


def log_output_failures() -> int:
    """返回本进程累计的输出失败次数。重新配置日志不会清零。"""
    with _count_lock:
        return _failures


def _count_failure() -> None:
    global _failures
    with _count_lock:
        _failures += 1


def _write_line(message: str) -> None:
    if getattr(_writer, "active", False):
        # 输出器自身再打日志时，不能递归进入同一把写锁。
        _count_failure()
        return
    _writer.active = True
    try:
        with _write_lock:
            stream = sys.stdout
            line = message + "\n"
            if stream.write(line) != len(line):
                # 可能已有部分内容写出，重试会重复记录。
                _count_failure()
                return
            stream.flush()
    except Exception:
        # 写入和刷新都可能失败。禁止把原文或输出异常再交给日志系统。
        _count_failure()
    finally:
        _writer.active = False


class _SafeOutput:
    """structlog 在渲染完成后按级别调用对应方法，所有方法共用一次写入。"""

    debug = info = warning = error = critical = exception = staticmethod(_write_line)


def _standard_output(message: str) -> None:
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        _write_line(message)
        return
    # 只把渲染后的安全文本交给线程，不排队保存原始 LogRecord 或异常对象。
    if not _pending.acquire(blocking=False):
        _count_failure()
        return

    def write_and_release() -> None:
        try:
            _write_line(message)
        finally:
            # 不依赖事件循环继续运行才能归还名额。
            _pending.release()

    try:
        loop.run_in_executor(None, write_and_release)
    except Exception:
        _pending.release()
        _count_failure()


def configure_logging(level: str = "INFO", fmt: str = "console", service: str = "backend") -> None:
    """在进程启动时调用一次。重复调用会重建配置（测试里可安全重入）。"""

    if type(service) is not str or service not in _OPERATIONS:
        raise ValueError("unknown logging service")
    levels = logging.getLevelNamesMapping()
    if type(level) is not str or level.upper() not in levels:
        raise ValueError("unknown logging level")
    threshold = levels[level.upper()]

    renderer: Any
    if fmt == "json":
        renderer = structlog.processors.JSONRenderer(ensure_ascii=False)
    else:
        try:
            colors = sys.stdout.isatty()
        except Exception:
            # 标准输出已关闭时，检查终端类型也可能失败。
            colors = False
        renderer = structlog.dev.ConsoleRenderer(colors=colors)

    def render(logger: Any, method: str, fields: dict[str, Any]) -> str:
        severity = "error" if method == "exception" else method
        if levels[severity.upper()] < threshold:
            raise structlog.DropEvent
        return render_record(logger, method, severity, fields)

    def render_record(logger: Any, method: str, severity: str, fields: dict[str, Any]) -> str:
        # 编号单独保存，不能让渲染器对记录的修改污染备用输出。
        ids: dict[str, str] = {}
        try:
            _add_request_id(logger, method, ids)
            record = _safe_record(service, severity, fields)
            record.update(ids)
            # 根据已登记操作补入固定值，不采信调用方提供的状态码和错误码。
            if record["operation"] == "api_internal_error":
                record.update(status_code=500, error_code="INTERNAL_ERROR")
            elif record["operation"] == "http_response_started":
                # 只读响应发送期间绑定的元数据，不解包 Uvicorn 的原始请求行。
                if response := _response_ctx.get():
                    record.update(route=response[0], status_code=response[1])
            elif record["operation"] == "http_invalid_request":
                record["route"] = "unmatched"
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
        # 输出器只负责写入。级别判断和渲染使用同一份阈值。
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
        logger_factory=lambda *args: _SafeOutput(),
        cache_logger_on_first_use=False,
    )

    class StandardHandler(logging.Handler):
        def handle(self, record: logging.LogRecord) -> bool:
            # 这里没有共享格式化状态，只在实际写入时加锁。否则标准日志器与
            # 输出流中的日志回调可能以相反顺序持锁，事件循环也会被拖住。
            if getattr(_writer, "active", False) or getattr(_writer, "handling", False):
                _count_failure()
                return False
            _writer.handling = True
            try:
                selected = self.filter(record)
                if not selected:
                    return False
                self.emit(selected if isinstance(selected, logging.LogRecord) else record)
                return True
            finally:
                _writer.handling = False

        def emit(self, record: logging.LogRecord) -> None:
            # 不调用 getMessage 或 format。它们会展开参数、异常链和堆栈。
            source = record.name
            client = type(source) is str and source.partition(".")[0] in {"httpx", "httpcore"}
            operation = "http_client_log" if client else "standard_log"
            if service == "backend" and type(source) is str:
                if source == "uvicorn.access" and _response_ctx.get() is not None:
                    operation = "http_response_started"
                elif source in ("uvicorn.error", "uvicorn.asgi"):
                    operation = (
                        "http_server_error"
                        if record.levelno >= logging.ERROR
                        else "http_server_log"
                    )
                    if type(record.msg) is str and record.msg == "Invalid HTTP request received.":
                        operation = "http_invalid_request"
            # 自定义级别名也可能含自由文本，只用数值归入固定级别。
            if record.levelno >= logging.CRITICAL:
                severity = "critical"
            elif record.levelno >= logging.ERROR:
                severity = "error"
            elif record.levelno >= logging.WARNING:
                severity = "warning"
            elif record.levelno >= logging.INFO:
                severity = "info"
            else:
                severity = "debug"
            # 标准库已按原始数值判断门槛，归类后再次过滤会误丢自定义级别。
            _standard_output(render_record(None, severity, severity, {"event": operation}))

    # basicConfig 遇到预装处理器会静默跳过。解除原文出口，不关闭宿主拥有的流。
    root = logging.getLogger()
    handler = StandardHandler(threshold)
    if service == "backend":
        protect_uvicorn(handler)
    root.addHandler(handler)
    root.setLevel(threshold)
    for previous in root.handlers.copy():
        if previous is not handler:
            root.removeHandler(previous)
    # 已创建的子日志器可能自行写出原文并关闭传播。Python 3.11 尚无 getChildren。
    clients = [logging.getLogger(name) for name in ("httpx", "httpcore")]
    clients.extend(
        log
        for name, log in root.manager.loggerDict.copy().items()
        if name.startswith(("httpx.", "httpcore.")) and isinstance(log, logging.Logger)
    )
    for client in clients:
        client.propagate = True
        for previous in client.handlers.copy():
            client.removeHandler(previous)
        # 普通请求仅在调试时保留安全类别，警告和错误仍遵守全局门槛。
        if client.name in ("httpx", "httpcore"):
            client.setLevel(
                threshold if threshold <= logging.DEBUG else max(threshold, logging.WARNING)
            )
        else:
            client.setLevel(logging.NOTSET)


def get_logger(name: str | None = None) -> Any:
    return structlog.get_logger(name)


async def log_backend_lifecycle(operation: Literal["backend_started", "backend_stopped"]) -> None:
    try:
        await get_logger().ainfo(operation)
    except Exception:
        # 线程池可能在写入前就拒绝任务。普通日志丢失不能阻止启停，取消仍向上传播。
        _count_failure()


_response_ctx: ContextVar[tuple[str, int] | None] = ContextVar("http_response", default=None)


@contextmanager
def response_context(route: object, status: object) -> Iterator[None]:
    # 只登记公开探针的固定模板。未知路由不能回退到请求路径或查询串。
    if type(route) is not str or route not in ("/healthz", "/readyz"):
        route = "unmatched"
    response = (route, status) if type(status) is int and 100 <= status <= 599 else None
    token = _response_ctx.set(response)
    try:
        yield
    finally:
        _response_ctx.reset(token)


class _UvicornFilter(logging.Filter):
    """在 Uvicorn 自有的格式化器之前截住访问记录、协议错误和堆栈。"""

    def __init__(self, handler: logging.Handler | None) -> None:
        super().__init__()
        self.handler = handler

    def filter(self, record: logging.LogRecord) -> bool:
        # 仅放行已知的固定启停提示。其他记录走安全输出，不调用原始格式化器。
        if record.name == "uvicorn.error" and _lifecycle_message(record):
            return True
        if self.handler is None:
            # 若误关 lifespan，完整日志器不会安装。仍禁止把请求交还默认格式化器。
            _standard_output(
                json.dumps(
                    {
                        "timestamp": datetime.now(UTC).isoformat(),
                        "service": "backend",
                        "level": "error",
                        "operation": "http_logging_unavailable",
                    }
                )
            )
        elif record.levelno >= self.handler.level:
            self.handler.handle(record)
        return False


def _lifecycle_message(record: logging.LogRecord) -> bool:
    # Uvicorn 会直接打印 levelname。自定义级别名也可能携带自由文本。
    if type(record.levelname) is not str or (record.levelno, record.levelname) not in {
        (logging.INFO, "INFO"),
        (logging.ERROR, "ERROR"),
    }:
        return False
    if type(record.msg) is not str or record.exc_info or record.exc_text or record.stack_info:
        return False
    if record.msg in {"Started server process [%d]", "Finished server process [%d]"}:
        valid = type(record.args) is tuple and len(record.args) == 1 and type(record.args[0]) is int
    else:
        valid = (
            type(record.args) is tuple
            and not record.args
            and record.msg
            in {
                "Waiting for application startup.",
                "Application startup complete.",
                "Application startup failed. Exiting.",
                "Shutting down",
                "Waiting for application shutdown.",
                "Application shutdown complete.",
                "Application shutdown failed. Exiting.",
                "backend: startup_failed",
                "backend: shutdown_failed",
            }
        )
    # 终端着色模式可以绕过 msg 使用另一份文案。
    if valid:
        record.__dict__.pop("color_message", None)
    return valid


def protect_uvicorn(handler: logging.Handler | None = None) -> None:
    for name in ("uvicorn.access", "uvicorn.error", "uvicorn.asgi"):
        logger = logging.getLogger(name)
        # 先装新过滤器，再卸下旧实例，重复配置时不留下原文直出的窗口。
        previous_filters = logger.filters.copy()
        logger.addFilter(_UvicornFilter(handler))
        for previous in previous_filters:
            if isinstance(previous, _UvicornFilter):
                logger.removeFilter(previous)
