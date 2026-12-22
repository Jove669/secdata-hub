"""TC-LOG-004：在同一事件循环内交错请求，观察日志和响应发送时的上下文。"""

import asyncio
import json
from base64 import b64encode
from contextvars import Context
from io import StringIO
from uuid import UUID

import pytest
import structlog
from fastapi import BackgroundTasks, Request
from fastapi.responses import PlainTextResponse, StreamingResponse
from httpx import ASGITransport, AsyncClient

from app.core.logging import _add_request_id, request_id_ctx, trace_context, trace_id_ctx
from app.main import create_app

pytestmark = pytest.mark.unit


def _ids() -> tuple[str | None, str | None]:
    return request_id_ctx.get(), trace_id_ctx.get()


@pytest.mark.parametrize("second_id", ["req-first", "req-second"])
async def test_interleaved_requests_keep_their_own_logs(second_id: str) -> None:
    app = create_app()
    first_started = asyncio.Event()
    second_started = asyncio.Event()
    first_finished = asyncio.Event()
    output = StringIO()
    log = structlog.wrap_logger(
        structlog.PrintLogger(file=output),
        processors=[_add_request_id, structlog.processors.JSONRenderer()],
    )
    forged = "01234567-89ab-4cde-8012-3456789abcde"

    def assert_no_forgery(text: str) -> None:
        # 两个标记仅含字母、数字和连字符，JSON 与 URL 转义后仍是原值。
        for marker in (forged, "req-forged"):
            assert marker not in text
            assert b64encode(marker.encode()).decode() not in text

    @app.get("/work/{name}")
    async def work(name: str):
        log.info("start", name=name, request_id="req-forged", trace_id=forged)
        if name == "first":
            first_started.set()
            await second_started.wait()
        else:
            second_started.set()
            await first_finished.wait()
        log.info("finish", name=name)
        return {"done": True}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:

        async def fetch(name: str, rid: str) -> None:
            headers = {"X-Request-Id": rid, "X-Trace-Id": forged}
            response = await client.get(f"/work/{name}", headers=headers)
            assert response.status_code == 200
            assert response.headers["X-Request-Id"] == rid
            assert "X-Trace-Id" not in response.headers
            assert response.json() == {"done": True}
            assert_no_forgery(str(response.headers.raw) + response.text)
            assert _ids() == (None, None)
            if name == "first":
                first_finished.set()

        async with asyncio.timeout(5), asyncio.TaskGroup() as group:
            group.create_task(fetch("first", "req-first"))
            await first_started.wait()
            group.create_task(fetch("second", second_id))

    records = [json.loads(line) for line in output.getvalue().splitlines()]
    assert all(set(item) == {"name", "event", "request_id", "trace_id"} for item in records)
    assert [(item["name"], item["event"]) for item in records] == [
        ("first", "start"),
        ("second", "start"),
        ("first", "finish"),
        ("second", "finish"),
    ]
    traces = set()
    for name, rid in (("first", "req-first"), ("second", second_id)):
        pair = [item for item in records if item["name"] == name]
        assert {item["request_id"] for item in pair} == {rid}
        (trace,) = {item["trace_id"] for item in pair}
        assert UUID(trace).version == 4
        traces.add(trace)
    assert len(traces) == 2
    assert_no_forgery(output.getvalue())


async def test_exception_handler_can_still_read_both_ids() -> None:
    app = create_app()
    seen = []

    @app.get("/fail")
    async def fail():
        seen.append(_ids())
        raise RuntimeError("synthetic")

    @app.exception_handler(Exception)
    async def handler(request: Request, exc: Exception):
        seen.append(_ids())
        return PlainTextResponse("failed", status_code=500)

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    with trace_context("req-parent"):
        parent = _ids()
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/fail", headers={"X-Request-Id": "req-child"})
        assert _ids() == parent
    assert response.status_code == 500
    assert response.headers["X-Request-Id"] == "req-child"
    assert len(seen) == 2 and seen[0] == seen[1]
    assert seen[0][0] == "req-child"
    assert seen[0][1] and seen[0][1] != parent[1]
    assert _ids() == (None, None)


@pytest.mark.parametrize("mode", ["complete", "disconnect", "cancel", "timeout"])
async def test_stream_preserves_ids_until_send_finishes(mode: str) -> None:
    app = create_app()
    events = []
    entered = asyncio.Event()
    restored = []

    @app.get("/stream")
    async def stream():
        async def chunks():
            yield b"first"
            yield b"second"

        events.append(("route", _ids()))
        return StreamingResponse(chunks())

    async def receive():
        await asyncio.Event().wait()

    async def send(message):
        events.append((message["type"], _ids()))
        if message.get("body") == b"first":
            entered.set()
            if mode == "disconnect":
                raise OSError("synthetic disconnect")
            if mode == "cancel":
                await asyncio.Event().wait()
            if mode == "timeout":
                deadline.reschedule(asyncio.get_running_loop().time())
                await asyncio.Event().wait()

    async def dispatch():
        scope = {
            "type": "http",
            "asgi": {"spec_version": "2.4"},
            "method": "GET",
            "path": "/stream",
            "query_string": b"",
            "scheme": "http",
            "headers": [(b"x-request-id", b"req-stream")],
        }
        try:
            await app(scope, receive, send)
        finally:
            restored.append(_ids())

    with trace_context("req-parent"):
        parent = _ids()
        async with asyncio.timeout(5):
            if mode == "cancel":
                task = asyncio.create_task(dispatch())
                try:
                    await entered.wait()
                finally:
                    task.cancel()
                    with pytest.raises(asyncio.CancelledError):
                        await task
            elif mode == "disconnect":
                with pytest.raises(Exception) as caught:
                    await dispatch()
                assert type(caught.value).__name__ == "ClientDisconnect"
            elif mode == "timeout":
                # 整个请求的截止时间到期。发送层的 OSError 会被框架视为断连。
                with pytest.raises(TimeoutError):
                    async with asyncio.timeout(None) as deadline:
                        await dispatch()
                assert deadline.expired()
            else:
                await dispatch()
    assert restored == [parent]
    assert _ids() == (None, None)
    assert [name for name, _ in events] == [
        "route",
        "http.response.start",
        *(["http.response.body"] * (3 if mode == "complete" else 1)),
    ]
    assert all(ids == events[0][1] for _, ids in events)
    rid, trace = events[0][1]
    assert rid == "req-stream" and trace and trace != parent[1]


async def test_background_work_has_its_own_trace() -> None:
    app = create_app()
    seen = {}
    before = {}
    after = {}
    release = asyncio.Event()

    async def job(name: str):
        before[name] = _ids()
        with trace_context():
            if name == "detached":
                await release.wait()
            seen[name] = _ids()
        after[name] = _ids()

    async with asyncio.timeout(5), asyncio.TaskGroup() as group:

        @app.get("/schedule")
        async def schedule(tasks: BackgroundTasks):
            seen["request"] = _ids()
            tasks.add_task(job, "background")
            group.create_task(job("detached"), context=Context())
            return {"scheduled": True}

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/schedule", headers={"X-Request-Id": "req-job"})
        assert response.status_code == 200
        assert _ids() == (None, None)
        release.set()
    assert seen["request"][0] == "req-job"
    assert before == after == {"background": seen["request"], "detached": (None, None)}
    assert seen["background"][0] is seen["detached"][0] is None
    assert all(trace for _, trace in seen.values())
    assert len({trace for _, trace in seen.values()}) == 3
    assert _ids() == (None, None)
    assert _add_request_id(None, "info", {"request_id": "req-forged", "trace_id": "bad"}) == {}
