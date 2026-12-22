"""TC-LOG-001 / TC-SEC-001：捕获真实 structlog 配置输出，标记全部为合成数据。"""

import json
import logging
import re
from base64 import b64encode
from datetime import datetime, timedelta
from urllib.parse import quote

import pytest
import structlog

from app.core.logging import configure_logging, get_logger, trace_context, trace_id_ctx

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def restore_logging():
    # 全局配置会影响随后运行的测试。退出时还原进入前的处理器和绑定字段。
    original = structlog.get_config()
    configured = structlog.is_configured()
    context = structlog.contextvars.get_contextvars()
    root = logging.getLogger()
    original_level, handlers = root.level, root.handlers.copy()
    try:
        yield
    finally:
        if configured:
            structlog.configure(**original)
        else:
            structlog.reset_defaults()
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(**context)
        # 没有预装处理器时 basicConfig 会把捕获流挂到根日志器上。
        for handler in root.handlers.copy():
            if handler not in handlers:
                root.removeHandler(handler)
                handler.close()
        root.setLevel(original_level)


def _assert_absent(text: str, *markers: str) -> None:
    for marker in markers:
        for variant in (
            marker,
            marker.replace("/", "\\/"),
            quote(marker, safe=""),
            b64encode(marker.encode()).decode(),
        ):
            assert variant not in text


@pytest.mark.parametrize("fmt", ["json", "console"])
def test_only_trusted_fields_survive(fmt, capsys):
    configure_logging(fmt=fmt)
    structlog.contextvars.bind_contextvars(service="fake/context", token="private/context")
    log = get_logger("private/logger").bind(password="private/bound")
    with trace_context("req-check-38"):
        trace = trace_id_ctx.get()
        try:
            raise ValueError("private/exception")
        except ValueError:
            log.exception(
                "backend_started",
                PaSsWoRd="private/password",
                extra=[{"secret": ["private/nested"]}],
                arbitrary="private/unknown",
                payload=b"private/bytes",
                stack_info=True,
                stack="private/stack",
                service="fake/service",
                level="fake/level",
                timestamp="fake/time",
                operation="fake/operation",
                request_id="req-forged",
                trace_id="fake/trace",
                tenant_id="fake/tenant",
                error_code="fake/code",
            )

    out, err = capsys.readouterr()
    assert err == ""
    (line,) = out.splitlines()
    assert trace
    expected = {
        "operation": "backend_started",
        "service": "backend",
        "level": "error",
        "request_id": "req-check-38",
        "trace_id": trace,
    }
    if fmt == "json":
        record = json.loads(line)
        timestamp = record.pop("timestamp")
        assert record == expected
    else:
        timestamp = line.split()[0]
        assert "[error" in line
        for key in ("operation", "service", "request_id", "trace_id"):
            assert f"{key}={expected[key]}" in line
    assert datetime.fromisoformat(timestamp).utcoffset() == timedelta(0)
    assert not re.search(r"Traceback|Stack \(|ValueError|PaSsWoRd|password|payload", line)
    _assert_absent(
        line,
        *(
            f"private/{k}"
            for k in [
                "context",
                "logger",
                "bound",
                "exception",
                "password",
                "nested",
                "unknown",
                "bytes",
                "stack",
            ]
        ),
        *(
            f"fake/{k}"
            for k in ["context", "service", "level", "time", "operation", "trace", "tenant", "code"]
        ),
        "req-forged",
    )


@pytest.mark.parametrize("fmt", ["json", "console"])
def test_rejects_unregistered_events_and_format_arguments(fmt, capsys):
    configure_logging(fmt=fmt)
    log = get_logger()
    with trace_context("req-outer"):
        trace = trace_id_ctx.get()
        log.info("unknown/free-text")
        log.info("processor_started")
        log.info("backend_started %s", "private/arg")
        log.info("backend_started %d", "private/malformed")
        log.info(b"private/event")
        log.info("backend_started", "private/extra")
    out, err = capsys.readouterr()
    assert err == ""
    lines = out.splitlines()
    assert len(lines) == 6
    for line in lines:
        # 兜底记录用独立的固定 JSON 格式，不能带客户端传入的请求编号。
        record = json.loads(line)
        assert datetime.fromisoformat(record.pop("timestamp")).utcoffset() == timedelta(0)
        assert record == {
            "level": "info",
            "service": "backend",
            "operation": "log_sanitization_failed",
            "trace_id": trace,
        }
    _assert_absent(
        out,
        "unknown/free-text",
        "private/arg",
        "private/malformed",
        "private/event",
        "private/extra",
        "req-outer",
    )


@pytest.mark.parametrize("service", ["backend", "collector", "processor", "dispatcher"])
def test_registered_lifecycle_events_and_level(service, capsys):
    configure_logging(level="WARNING", fmt="json", service=service)
    log = get_logger()
    assert log.get_effective_level() == logging.WARNING
    assert log.is_enabled_for(logging.WARNING)
    assert not log.is_enabled_for(logging.INFO)
    log.info(f"{service}_started")
    assert capsys.readouterr() == ("", "")
    configure_logging(fmt="json", service=service)
    assert log.get_effective_level() == logging.INFO
    names = [f"{service}_started"]
    if service == "backend":
        names.append("backend_stopped")
    else:
        names.extend([f"{service}_not_implemented", f"{service}_exited"])
    for name in names:
        log.info(name, hint="private/hint", env="private/env", host="private/host")
    out, err = capsys.readouterr()
    assert not err
    records = [json.loads(line) for line in out.splitlines()]
    assert [item["operation"] for item in records] == names
    for item in records:
        assert set(item) == {"timestamp", "level", "service", "operation"}
        assert item["service"] == service
        assert item["level"] == "info"


@pytest.mark.parametrize("fmt", ["json", "console"])
def test_renderer_failure_never_retries_the_original_event(fmt, capsys, monkeypatch):
    calls = []

    def broken_renderer(self, logger, method, record):
        calls.append(record.copy())
        raise RuntimeError("private/render-error")

    renderer = structlog.processors.JSONRenderer if fmt == "json" else structlog.dev.ConsoleRenderer
    monkeypatch.setattr(renderer, "__call__", broken_renderer)
    configure_logging(fmt=fmt)
    get_logger().warning("backend_stopped", password="private/original")
    out, err = capsys.readouterr()
    assert err == ""
    (filtered,) = calls
    assert set(filtered) == {"timestamp", "service", "operation", "level"}
    assert filtered["operation"] == "backend_stopped"
    (line,) = out.splitlines()
    record = json.loads(line)
    assert datetime.fromisoformat(record.pop("timestamp")).utcoffset() == timedelta(0)
    assert record == {
        "level": "warning",
        "service": "backend",
        "operation": "log_sanitization_failed",
    }
    _assert_absent(line, "private/original", "private/render-error")
