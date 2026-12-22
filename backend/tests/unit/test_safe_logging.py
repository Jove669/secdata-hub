"""TC-LOG-001 / TC-SEC-001：捕获真实 structlog 配置输出，标记全部为合成数据。"""

import json
import logging
import re
from base64 import b64encode
from datetime import datetime, timedelta
from urllib.parse import quote

import pytest
import structlog

from app.core import logging as app_logging
from app.core.logging import configure_logging, get_logger, trace_context, trace_id_ctx

pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("restore_logging")]


def _assert_absent(text: str, *markers: str) -> None:
    for marker in markers:
        for variant in (
            marker,
            marker.replace("/", "\\/"),
            json.dumps(marker)[1:-1],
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


def _assert_info_line(line, fmt, **fields):
    """两种输出都要有完整的安全字段，漏掉整条日志也算失败。"""
    expected = {"service": "backend", "operation": "backend_started", **fields}
    if fmt == "json":
        record = json.loads(line)
        timestamp = record.pop("timestamp")
        assert record == {"level": "info", **expected}
    else:
        # 控制台会对齐级别，字段顺序不影响含义。
        timestamp, rest = line.split(maxsplit=1)
        level, body = rest.split("]", 1)
        assert level.rstrip() == "[info"
        assert sorted(body.split()) == sorted(f"{k}={v}" for k, v in expected.items())
    assert datetime.fromisoformat(timestamp).utcoffset() == timedelta(0)


@pytest.mark.parametrize("fmt", ["json", "console"])
def test_request_id_is_kept_whole_or_omitted(fmt, capsys):
    configure_logging(fmt=fmt)
    log = get_logger()
    valid = "req-" + "a" * 60
    assert len(valid) == 64
    # 直接注入上下文，单独检查日志层。HTTP 入口遇到非法编号时会先替换它。
    for rid in (valid, valid + "b", "req-line\r\nprivate/control", "req-tab\t", "req-\x00"):
        with trace_context(rid):
            trace = trace_id_ctx.get()
            log.info("backend_started", request_id="req-fake", trace_id="private/trace")
        out, err = capsys.readouterr()
        assert err == ""
        (line,) = out.splitlines()
        assert trace
        if rid == valid:
            _assert_info_line(line, fmt, request_id=rid, trace_id=trace)
        else:
            _assert_info_line(line, fmt, trace_id=trace)
            # 65 字符的值截掉末尾也能通过格式检查，必须连合法前缀一起排除。
            _assert_absent(out, rid, valid)
        _assert_absent(out, "req-fake", "private/trace", "private/control")


@pytest.mark.parametrize("fmt", ["json", "console"])
@pytest.mark.parametrize("duration", [float("nan"), float("inf"), -float("inf")])
def test_unsafe_optional_fields_are_not_expanded(fmt, duration, capsys):
    configure_logging(fmt=fmt)
    calls = []

    class Unprintable:
        def __str__(self):
            # 即使日志器捕获并吞掉错误，调用记录也能证明它读过这个对象。
            calls.append("converted")
            raise ValueError("private/conversion")

        __repr__ = __str__

    class TrackedList(list):
        # 输出里看不到内容，也有可能是遍历后才丢弃。单独记录迭代尝试。
        def __iter__(self):
            calls.append("iterated")
            return super().__iter__()

    value = Unprintable()
    nested = TrackedList(["private/cycle", value])
    nested.append(nested)
    with trace_context("req-boundary"):
        trace = trace_id_ctx.get()
        get_logger().info(
            "backend_started",
            duration_ms=duration,
            payload=nested,
            hint=value,
            tenant_id="private/tenant",
            error_code="private/long" + "z" * 4096,
            service="private/service\nforged",
            request_id="req-fake",
            trace_id="private/trace",
        )
    out, err = capsys.readouterr()
    assert calls == []
    assert err == ""
    (line,) = out.splitlines()
    assert trace
    _assert_info_line(line, fmt, request_id="req-boundary", trace_id=trace)
    _assert_absent(
        out,
        "private/conversion",
        "private/cycle",
        "private/tenant",
        "private/long",
        "private/service",
        "req-fake",
        "private/trace",
    )


@pytest.mark.parametrize("fmt", ["json", "console"])
def test_invalid_operation_cannot_inject_or_suppress_another_record(fmt, capsys):
    configure_logging(fmt=fmt)
    log = get_logger()
    invalid = ("x" * 64, "x" * 65, "backend_started\nprivate/line", "backend_started" + "x" * 4096)
    with trace_context("req-recover"):
        trace = trace_id_ctx.get()
        assert trace
        for name in invalid:
            log.info(name, operation="backend_started")
            # 每次单独收取，防止一次漏写与另一次重复写入在总数上相互抵消。
            out, err = capsys.readouterr()
            assert err == ""
            (line,) = out.splitlines()
            record = json.loads(line)
            assert datetime.fromisoformat(record.pop("timestamp")).utcoffset() == timedelta(0)
            assert record == {
                "service": "backend",
                "operation": "log_sanitization_failed",
                "level": "info",
                "trace_id": trace,
            }
            _assert_absent(line, name, "private/line", "req-recover")
        log.info("backend_started")
    out, err = capsys.readouterr()
    assert err == ""
    (recovered,) = out.splitlines()
    _assert_info_line(recovered, fmt, request_id="req-recover", trace_id=trace)


@pytest.mark.parametrize("fmt", ["json", "console"])
@pytest.mark.parametrize("failure", ["_safe_record", "_current_trace_id", "valid_request_id"])
def test_field_failure_is_not_retried(fmt, failure, capsys, monkeypatch):
    configure_logging(fmt=fmt)
    log = get_logger()
    calls = []

    def broken(*args):
        calls.append(failure)
        raise RuntimeError("private/filter")

    with trace_context("req-fallback"):
        trace = trace_id_ctx.get()
        assert trace
        # 只让本次调用失败。恢复后用同一个日志器和上下文验证正常输出。
        with monkeypatch.context() as patch:
            patch.setattr(app_logging, failure, broken)
            log.info("backend_started", password="private/original", trace_id="private/trace")
        log.info("backend_started")

    out, err = capsys.readouterr()
    assert err == ""
    assert calls == [failure]
    fallback, recovered = out.splitlines()
    record = json.loads(fallback)
    assert datetime.fromisoformat(record.pop("timestamp")).utcoffset() == timedelta(0)
    expected = {"operation": "log_sanitization_failed", "level": "info", "service": "backend"}
    # 连追踪编号本身都无法校验时，宁可不写，也不能回退到调用方提供的值。
    if failure != "_current_trace_id":
        expected["trace_id"] = trace
    assert record == expected
    _assert_absent(fallback, "req-fallback", "private/filter", "private/original", "private/trace")
    _assert_info_line(recovered, fmt, request_id="req-fallback", trace_id=trace)


@pytest.mark.parametrize("fmt", ["json", "console"])
def test_renderer_cannot_change_the_fallback_trace(fmt, capsys, monkeypatch):
    configure_logging(fmt=fmt)
    calls = []

    def corrupt_then_fail(self, logger, method, record):
        calls.append(record["trace_id"])
        # 模拟渲染器已经原地改写记录才失败。备用输出不能从这份记录取值。
        record["trace_id"] = "private/replaced"
        raise RuntimeError("private/render")

    renderer = structlog.processors.JSONRenderer if fmt == "json" else structlog.dev.ConsoleRenderer
    with trace_context("req-render"):
        trace = trace_id_ctx.get()
        assert trace
        with monkeypatch.context() as patch:
            patch.setattr(renderer, "__call__", corrupt_then_fail)
            get_logger().info("backend_started", token="private/input")
        get_logger().info("backend_started")
    out, err = capsys.readouterr()
    assert not err
    assert calls == [trace]
    fallback, recovered = out.splitlines()
    record = json.loads(fallback)
    assert datetime.fromisoformat(record.pop("timestamp")).utcoffset() == timedelta(0)
    assert record == {
        "operation": "log_sanitization_failed",
        "level": "info",
        "service": "backend",
        "trace_id": trace,
    }
    _assert_absent(fallback, "req-render", "private/replaced", "private/render", "private/input")
    _assert_info_line(recovered, fmt, request_id="req-render", trace_id=trace)
