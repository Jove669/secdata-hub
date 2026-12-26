"""TC-LOG-010。真实 Uvicorn、HTTP 字节和两条标准流，不开放监听端口。"""

import asyncio
import json
import logging
import os
import re
import socket
import subprocess
import sys
from base64 import b64encode
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote
from uuid import UUID

import pytest
import uvicorn
from fastapi.responses import StreamingResponse

pytestmark = pytest.mark.unit


async def _exchange(server, target, rid, *, malformed=False):
    # 将已连接的一端交给服务器的实际协议类，另一端像浏览器一样收发 HTTP。
    client, peer = socket.socketpair()
    with client, peer:
        client.setblocking(False)
        peer.setblocking(False)
        loop = asyncio.get_running_loop()
        transport, _ = await loop.connect_accepted_socket(
            lambda: server.config.http_protocol_class(
                config=server.config,
                server_state=server.server_state,
                app_state=server.lifespan.state,
            ),
            peer,
        )
        try:
            headers = "bad header\r\n" if malformed else ""
            request = (
                f"GET {target}?q=sample/query HTTP/1.1\r\nHost: localhost\r\n"
                f"X-Request-Id: {rid}\r\nCookie: sample/cookie\r\n"
                f"Authorization: Bearer sample/header\r\n{headers}Connection: close\r\n\r\n"
            )
            await loop.sock_sendall(client, request.encode())
            response = b""
            while chunk := await loop.sock_recv(client, 4096):
                response += chunk
            assert response.count(b"HTTP/1.1 ") == 1
            assert b"sample/" not in response and b"Traceback" not in response
            head, body = response.split(b"\r\n\r\n", 1)
            if not malformed:
                assert b"x-request-id: " + rid.encode() + b"\r\n" in head.lower() + b"\r\n"
            return int(head.split()[1]), body
        finally:
            transport.close()


async def _serve(protocol, lifespan):
    server = uvicorn.Server(uvicorn.Config("app.main:app", http=protocol, lifespan=lifespan))
    server.config.load()
    from app.main import app

    # 仅在测试子进程添加路由。先送出部分正文，再模拟生成后续内容时发生异常。
    @app.get("/api/v1/sample/stream")
    async def stream():
        async def chunks():
            yield b"part"
            raise RuntimeError("sample/exception")

        return StreamingResponse(chunks())

    task = asyncio.create_task(server.serve(sockets=[]))
    try:
        while not server.started:
            if task.done():
                await task
                raise AssertionError("server did not start")
            await asyncio.sleep(0.01)
        status, body = await _exchange(server, "/%68ealthz", "req-health")
        assert status == 200 and json.loads(body)["status"] == "ok"
        if lifespan == "off":
            return
        status, _ = await _exchange(server, "/sample/missing", "req-missing")
        assert status == 404
        status, _ = await _exchange(server, "/sample/malformed", "req-bad", malformed=True)
        assert status == 400
        status, body = await _exchange(server, "/api/v1/sample/stream", "req-stream")
        # 只允许第一块正文。没有第二份错误响应，也不能以完整的分块结束符掩盖中断。
        assert status == 200 and body == b"4\r\npart\r\n"
        status, _ = await _exchange(server, "/healthz", "req-after")
        assert status == 200
    finally:
        server.should_exit = True
        await task


def _record(line, fmt):
    if fmt == "json":
        event = json.loads(line)
    else:
        timestamp, rest = line.split(maxsplit=1)
        level, fields = rest.split("]", 1)
        event = dict(item.split("=", 1) for item in fields.split())
        event.update(timestamp=timestamp, level=level[1:].strip())
        if "status_code" in event:
            event["status_code"] = int(event["status_code"])
    assert datetime.fromisoformat(event.pop("timestamp")).utcoffset() == timedelta(0)
    assert event.pop("service") == "backend"
    return event


def _run(tmp_path, fmt, protocol, lifespan="on"):
    work = tmp_path / "app"
    work.mkdir()
    env = {
        k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP") if k in os.environ
    }
    env.update(
        APP_ENV="test",
        LOG_FORMAT=fmt,
        DATABASE_URL="postgresql+asyncpg://example@127.0.0.1:1/example",
        REDIS_URL="redis://127.0.0.1:1/0",
    )
    result = subprocess.run(
        [sys.executable, "-I", "-X", "utf8", str(Path(__file__).resolve()), protocol, lifespan],
        env=env,
        cwd=work,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    output = result.stdout + result.stderr
    for suffix in ("query", "cookie", "header", "missing", "malformed", "stream", "exception"):
        marker = "sample/" + suffix
        for form in (
            marker,
            quote(marker, safe=""),
            marker.replace("/", "\\/"),
            b64encode(marker.encode()).decode(),
        ):
            assert form not in output
    assert not re.search(r"Traceback|HTTP/1\.1|GET /|%68ealthz|req-bad|Exception in ASGI", output)
    return result


@pytest.mark.parametrize("protocol", ["httptools", "h11"])
@pytest.mark.parametrize("fmt", ["json", "console"])
def test_http_server_outputs(tmp_path, fmt, protocol):
    from tests.unit.test_process_startup import _server_messages

    result = _run(tmp_path, fmt, protocol)
    _server_messages(result.stderr)
    events = [_record(line, fmt) for line in result.stdout.splitlines()]
    expected = {
        "req-health": ("/healthz", 200),
        "req-missing": ("unmatched", 404),
        "req-stream": ("unmatched", 200),
        "req-after": ("/healthz", 200),
    }
    traces = {}
    for event in events:
        if event["operation"] != "http_response_started":
            continue
        rid = event["request_id"]
        route, status = expected.pop(rid)
        trace = event["trace_id"]
        assert UUID(trace).version == 4 and trace not in traces.values()
        traces[rid] = trace
        assert event == dict(
            operation="http_response_started",
            level="info",
            request_id=rid,
            trace_id=trace,
            route=route,
            status_code=status,
        )
    assert not expected
    others = [e for e in events if e["operation"] != "http_response_started"]
    assert {"operation": "backend_started", "level": "info"} in others
    assert {"operation": "backend_stopped", "level": "info"} in others
    assert {"operation": "http_invalid_request", "level": "warning", "route": "unmatched"} in others
    assert {"operation": "http_server_error", "level": "error"} in others
    assert {
        "operation": "api_response_interrupted",
        "level": "error",
        "request_id": "req-stream",
        "trace_id": traces["req-stream"],
    } in others
    assert len(others) == 5


def test_lifespan_off_never_prints_request(tmp_path):
    result = _run(tmp_path, "json", "auto", lifespan="off")
    (line,) = result.stdout.splitlines()
    assert _record(line, "json") == {"level": "error", "operation": "http_logging_unavailable"}
    start, shutdown, finish = result.stderr.splitlines()
    assert re.fullmatch(r"INFO:\s+Started server process \[\d+\]", start)
    assert re.fullmatch(r"INFO:\s+Shutting down", shutdown)
    assert finish == start.replace("Started", "Finished")


@pytest.mark.usefixtures("restore_logging")
def test_uvicorn_filter_rejects_custom_levels_and_restores_context(capsys):
    from app.core.logging import configure_logging, response_context

    configure_logging(fmt="console")
    configure_logging(fmt="json")
    errors = logging.getLogger("uvicorn.error")
    record = errors.makeRecord(errors.name, logging.INFO, "", 0, "Shutting down", (), None)
    record.levelname = "sample/level"
    errors.handle(record)
    access = logging.getLogger("uvicorn.access")
    with pytest.raises(RuntimeError), response_context("/sample/route", 201):
        access.handle(access.makeRecord(access.name, logging.INFO, "", 0, "sample/path", (), None))
        raise RuntimeError("sample/abort")
    access.handle(access.makeRecord(access.name, logging.INFO, "", 0, "sample/path", (), None))
    out, err = capsys.readouterr()
    assert not err and "sample/" not in out
    assert [_record(line, "json") for line in out.splitlines()] == [
        {"level": "info", "operation": "http_server_log"},
        {
            "level": "info",
            "operation": "http_response_started",
            "route": "unmatched",
            "status_code": 201,
        },
        {"level": "info", "operation": "standard_log"},
    ]


if __name__ == "__main__":
    asyncio.run(_serve(sys.argv[1], sys.argv[2]))
