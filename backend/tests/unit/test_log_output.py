"""TC-LOG-008：分别验证标准日志进入时与安全记录写出时的故障。"""

import asyncio
import io
import json
import logging
import sys
import threading
from base64 import b64encode
from datetime import datetime, timedelta
from urllib.parse import quote

import httpx
import pytest

from app.core import logging as logs
from app.main import create_app

pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("restore_logging")]


def _check_event(line, fmt, level, operation, **ids):
    expected = {"service": "backend", "operation": operation, **ids}
    if fmt == "json":
        record = json.loads(line)
        timestamp = record.pop("timestamp")
        assert record == {"level": level, **expected}
    else:
        timestamp, rest = line.split(maxsplit=1)
        label, fields = rest.split("]", 1)
        assert label.rstrip() == "[" + level
        assert sorted(fields.split()) == sorted(f"{k}={v}" for k, v in expected.items())
    assert datetime.fromisoformat(timestamp).utcoffset() == timedelta(0)


@pytest.mark.parametrize("fmt", ["json", "console"])
def test_standard_exception_and_args_never_formatted(fmt, capsys):
    calls = []

    class Unprintable:
        def __str__(self):
            calls.append("converted")
            raise ValueError("sample/conversion")

        __repr__ = __str__

    # 模拟进程已装过输出器，重复配置也只能保留一个安全出口。
    old = io.StringIO()
    logging.getLogger().addHandler(logging.StreamHandler(old))
    logs.configure_logging(fmt=fmt)
    logs.configure_logging(fmt=fmt)
    logger = logging.getLogger("sample/source")
    with logs.trace_context("req-safe"):
        trace = logs.trace_id_ctx.get()
        try:
            raise RuntimeError("sample/outer") from ValueError("sample/cause")
        except RuntimeError:
            logger.exception(
                "sample/message %s", "sample/arg", stack_info=True, extra={"token": "sample/token"}
            )
        logger.warning("sample/format %s", Unprintable())
        logger.info("sample/%d", "sample/bad")
    out, err = capsys.readouterr()
    assert err == old.getvalue() == ""
    assert calls == []
    assert trace
    assert "sample" not in out and "Traceback" not in out
    for line, level in zip(out.splitlines(), ("error", "warning", "info"), strict=True):
        _check_event(line, fmt, level, "standard_log", request_id="req-safe", trace_id=trace)


@pytest.mark.parametrize("fmt", ["json", "console"])
@pytest.mark.parametrize("level", ["INFO", "DEBUG"])
def test_httpx_real_log_omits_url(fmt, level, capsys):
    old = io.StringIO()
    client_log = logging.getLogger("httpx")
    client_log.addHandler(logging.StreamHandler(old))
    client_log.propagate = False
    logs.configure_logging(level=level, fmt=fmt)
    # 只替代网络传输。请求组装和记录 URL 的代码使用真实 httpx。
    transport = httpx.MockTransport(lambda request: httpx.Response(200))
    with httpx.Client(transport=transport) as client:
        response = client.get("https://test.invalid/sample/path", params={"q": "sample/query"})
    assert response.status_code == 200
    client_log.warning("sample/warning %s", "sample/warnarg")
    out, err = capsys.readouterr()
    assert err == old.getvalue() == ""
    for marker in ("sample/path", "sample/query", "sample/warning", "sample/warnarg"):
        for value in (
            marker,
            marker.replace("/", "\\/"),
            quote(marker, safe=""),
            b64encode(marker.encode()).decode(),
        ):
            assert value not in out
    levels = ["info", "warning"] if level == "DEBUG" else ["warning"]
    for line, severity in zip(out.splitlines(), levels, strict=True):
        _check_event(line, fmt, severity, "http_client_log")


class FailingStream(io.StringIO):
    def __init__(self, failure):
        super().__init__()
        self.failure = failure
        self.lines = []
        self.flushes = 0

    def write(self, line):
        self.lines.append(line)
        if self.failure == "write":
            raise BrokenPipeError("sample/write")
        if self.failure == "short":
            return len(line) - 1
        return super().write(line)

    def flush(self):
        self.flushes += 1
        if self.failure == "flush":
            raise OSError("sample/flush")
        super().flush()


@pytest.mark.parametrize("fmt", ["json", "console"])
@pytest.mark.parametrize("failure", ["write", "flush", "short"])
def test_one_attempt_per_event_then_recovery(fmt, failure, monkeypatch, capsys):
    stream = FailingStream(failure)
    with monkeypatch.context() as patch:
        patch.setattr(sys, "stdout", stream)
        logs.configure_logging(fmt=fmt)
        count = logs.log_output_failures()
        log = logs.get_logger()
        log.info("backend_started", secret="sample/secret")
        logging.warning("sample/message %s", "sample/arg")
        log.info("sample/not-registered")
        assert logs.log_output_failures() == count + 3
        assert stream.flushes == (3 if failure == "flush" else 0)
        # 不重建日志器。下一次调用使用恢复后的通道，历史记录不会补写。
        stream.failure = None
        log.info("backend_started")
        logs.configure_logging(fmt=fmt)
        assert logs.log_output_failures() == count + 3
    assert capsys.readouterr() == ("", "")
    first, second, fallback, recovered = stream.lines
    _check_event(first, fmt, "info", "backend_started")
    _check_event(second, fmt, "warning", "standard_log")
    _check_event(fallback, "json", "info", "log_sanitization_failed")
    _check_event(recovered, fmt, "info", "backend_started")
    assert "sample" not in "".join(stream.lines)


async def test_output_failure_keeps_success_and_error(monkeypatch, capsys):
    app = create_app()

    @app.get("/api/v1/output/{mode}")
    async def output(mode: str):
        if mode == "fail":
            raise ValueError("sample/business")
        await logs.get_logger().ainfo("backend_started", note="sample/input")
        return {"ok": True}

    stream = FailingStream("write")
    with monkeypatch.context() as patch:
        patch.setattr(sys, "stdout", stream)
        logs.configure_logging(fmt="json")
        count = logs.log_output_failures()
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
            headers={"X-Request-Id": "req-output"},
        ) as client:
            ok = await client.get("/api/v1/output/ok")
            error = await client.get("/api/v1/output/fail")
        assert logs.log_output_failures() == count + 2
    assert capsys.readouterr() == ("", "")
    assert ok.status_code == 200 and ok.json() == {"ok": True}
    assert error.status_code == 500
    assert error.json() == {
        "error": {"code": "INTERNAL_ERROR", "message": "服务内部错误，请稍后重试"},
        "meta": {"requestId": "req-output"},
    }
    assert ok.headers["X-Request-Id"] == error.headers["X-Request-Id"] == "req-output"
    assert "sample" not in str(ok.headers) + str(error.headers) + "".join(stream.lines)
    assert [json.loads(line)["operation"] for line in stream.lines] == [
        "backend_started",
        "api_internal_error",
    ]


def test_httpcore_child_cannot_keep_a_private_output(monkeypatch, capsys):
    child = logging.getLogger("httpcore.connection")
    old = io.StringIO()
    # 独立子日志器原本绕过根处理器，包含此情况才能证明接管生效。
    monkeypatch.setattr(child, "handlers", [logging.StreamHandler(old)])
    monkeypatch.setattr(child, "propagate", False)
    monkeypatch.setattr(child, "level", logging.DEBUG)
    logs.configure_logging(fmt="json")
    child.info("sample/path")
    child.error("sample/connection %s", "sample/body")
    out, err = capsys.readouterr()
    assert err == old.getvalue() == ""
    (line,) = out.splitlines()
    _check_event(line, "json", "error", "http_client_log")


def test_custom_level_does_not_escape_or_expose_its_name(monkeypatch, capsys):
    names = logging.getLevelNamesMapping()
    monkeypatch.setattr(logging, "getLevelNamesMapping", lambda: {**names, "NOTICE": 25})
    logs.configure_logging(level="NOTICE", fmt="json")
    logging.info("sample/ignored")
    logging.log(25, "sample/message")
    out, err = capsys.readouterr()
    assert not err
    (line,) = out.splitlines()
    _check_event(line, "json", "info", "standard_log")


def test_reentrant_writer_stops_at_one_line(monkeypatch, capsys):
    class Reentrant(io.StringIO):
        def write(self, text):
            logging.warning("sample/nested")
            logs.get_logger().warning("sample/recursive")
            return super().write(text)

    stream = Reentrant()
    with monkeypatch.context() as patch:
        patch.setattr(sys, "stdout", stream)
        logs.configure_logging(fmt="json")
        count = logs.log_output_failures()
        logs.get_logger().info("backend_started")
        assert logs.log_output_failures() == count + 2
    assert capsys.readouterr() == ("", "")
    (line,) = stream.getvalue().splitlines()
    _check_event(line, "json", "info", "backend_started")


async def test_async_standard_output_is_bounded_and_off_loop(monkeypatch, capsys):
    loop = asyncio.get_running_loop()
    caller = threading.get_ident()
    started = asyncio.Event()
    release = threading.Event()
    finished = asyncio.Event()
    threads = []

    class SlowStream(io.StringIO):
        def write(self, text):
            threads.append(threading.get_ident())
            loop.call_soon_threadsafe(started.set)
            if not release.wait(timeout=3):
                raise TimeoutError("sample/timeout")
            return super().write(text)

        def flush(self):
            super().flush()
            loop.call_soon_threadsafe(finished.set)

    stream = SlowStream()
    with monkeypatch.context() as patch:
        patch.setattr(sys, "stdout", stream)
        # 把名额缩小到一个，确保第二条在第一条尚未完成时到达。
        slots = threading.BoundedSemaphore(1)
        patch.setattr(logs, "_pending", slots)
        logs.configure_logging(fmt="json")
        count = logs.log_output_failures()
        try:
            with logs.trace_context("req-worker"):
                trace = logs.trace_id_ctx.get()
                logging.warning("sample/one")
            await asyncio.wait_for(started.wait(), timeout=2)
            logging.error("sample/two")
            assert logs.log_output_failures() == count + 1
        finally:
            release.set()
        await asyncio.wait_for(finished.wait(), timeout=2)
        assert await asyncio.to_thread(slots.acquire, timeout=2)
        slots.release()
    assert capsys.readouterr() == ("", "")
    assert len(threads) == 1 and threads[0] != caller
    assert trace
    (line,) = stream.getvalue().splitlines()
    _check_event(line, "json", "warning", "standard_log", request_id="req-worker", trace_id=trace)


async def test_executor_unavailable_releases_slot(monkeypatch, capsys):
    def unavailable(*args):
        raise RuntimeError("sample/executor")

    slots = threading.BoundedSemaphore(1)
    monkeypatch.setattr(logs, "_pending", slots)
    monkeypatch.setattr(asyncio.get_running_loop(), "run_in_executor", unavailable)
    logs.configure_logging(fmt="json")
    count = logs.log_output_failures()
    logging.error("sample/message")
    assert logs.log_output_failures() == count + 1
    assert slots.acquire(blocking=False)
    slots.release()
    assert capsys.readouterr() == ("", "")


async def test_concurrent_failures_count_each_attempt(monkeypatch, capsys):
    stream = FailingStream("write")
    with monkeypatch.context() as patch:
        patch.setattr(sys, "stdout", stream)
        logs.configure_logging(fmt="json")
        count = logs.log_output_failures()
        log = logs.get_logger()
        await asyncio.gather(*(log.ainfo("backend_started") for _ in range(32)))
        assert logs.log_output_failures() == count + 32
    assert capsys.readouterr() == ("", "")
    assert len(stream.lines) == 32
    for line in stream.lines:
        _check_event(line, "json", "info", "backend_started")


def test_closed_stdout_does_not_break_console_setup(monkeypatch, capsys):
    stream = io.StringIO()
    stream.close()
    count = logs.log_output_failures()
    with monkeypatch.context() as patch:
        patch.setattr(sys, "stdout", stream)
        logs.configure_logging(fmt="console")
        logging.error("sample/closed")
        assert logs.log_output_failures() == count + 1
    logs.get_logger().info("backend_started")
    out, err = capsys.readouterr()
    assert err == ""
    _check_event(out, "console", "info", "backend_started")
