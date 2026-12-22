"""TC-LOG-005：临时路由只挂到本次测试创建的应用。"""

import asyncio
import json
from base64 import b64encode
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Literal
from urllib.parse import quote
from uuid import UUID

import pytest
from fastapi import HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import StreamingResponse
from httpx import ASGITransport, AsyncClient
from pydantic import BaseModel, Field

from app.core import logging as app_logging
from app.core.logging import (
    configure_logging,
    get_logger,
    request_id_ctx,
    trace_id_ctx,
)
from app.main import create_app

pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("restore_logging")]

ORIGIN = "https://allowed.invalid"


class Sample(BaseModel):
    count: int


@pytest.fixture
def error_app(monkeypatch):
    monkeypatch.setenv("CORS_ALLOW_ORIGINS", ORIGIN)
    app = create_app()

    @app.post("/api/v1/check/{item}", response_model=Sample)
    async def check(item: str, payload: Sample, page: int = 1):
        return payload

    @app.get("/api/v1/fail/{mode}", response_model=Sample)
    async def fail(mode: str):
        app.state.trace = trace_id_ctx.get()
        if mode == "response":
            return {"count": "private/response"}
        if mode == "http":
            raise HTTPException(
                500, detail="private/detail", headers={"X-Secret": "private/header"}
            )
        if mode == "cancel":
            raise asyncio.CancelledError
        raise RuntimeError("private/exception") from ValueError("private/cause")

    return app


def _assert_error(response, status, code, message, logs):
    assert response.status_code == status
    (rid,) = response.headers.get_list("X-Request-Id")
    assert response.json() == {
        "error": {"code": code, "message": message},
        "meta": {"requestId": rid},
    }
    assert response.headers["content-type"] == "application/json; charset=utf-8"
    assert response.headers["access-control-allow-origin"] == ORIGIN
    assert "x-request-id" in response.headers["access-control-expose-headers"].lower()
    _assert_no_markers(response, logs)
    assert (request_id_ctx.get(), trace_id_ctx.get()) == (None, None)
    return rid


def _assert_no_markers(response, logs):
    output = str(response.headers.raw) + response.text + logs
    for marker in (
        "private-path",
        "private/query",
        "private/body",
        "private/cookie",
        "private/auth",
        "private/rid",
        "private/response",
        "private/exception",
        "private/cause",
        "private/detail",
        "private/header",
        "private/json",
    ):
        for value in (
            marker,
            marker.replace("/", "\\/"),
            quote(marker, safe=""),
            b64encode(marker.encode()).decode(),
        ):
            assert value not in output
    assert "Traceback" not in output
    assert "X-Trace-Id" not in response.headers


@pytest.mark.parametrize(
    ("query", "body"),
    [
        ("private/query", b'{"count":1}'),
        ("1", b'{"count":"private/body"}'),
        ("1", b'{"count":"private/json"'),
        ("1", b"\xff"),
    ],
)
async def test_validation_returns_safe_400(error_app, capsys, query, body):
    configure_logging(fmt="json")
    # 先确认捕获通道可用，不能把空输出当作脱敏成功。
    get_logger().info("backend_started")
    assert json.loads(capsys.readouterr().out)["operation"] == "backend_started"
    headers = {
        "Content-Type": "application/json",
        "X-Request-Id": "private/rid",
        "Origin": ORIGIN,
        "Cookie": "sample=private/cookie",
        "Authorization": "Bearer private/auth",
    }
    async with AsyncClient(
        transport=ASGITransport(app=error_app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/api/v1/check/private-path", params={"page": query}, content=body, headers=headers
        )
    out, err = capsys.readouterr()
    assert not err
    rid = _assert_error(response, 400, "VALIDATION_ERROR", "请求参数不符合要求", out)
    assert UUID(rid).version == 4
    assert "private-path" not in response.text + out


@pytest.mark.parametrize("fmt", ["json", "console"])
@pytest.mark.parametrize("mode", ["exception", "response", "http"])
async def test_500_is_correlated_without_exposing_input(error_app, capsys, fmt, mode):
    configure_logging(fmt=fmt)
    # 保留 ASGITransport 默认的异常传播，避免隐藏应用向服务器重新抛出的异常。
    async with AsyncClient(
        transport=ASGITransport(app=error_app), base_url="http://test"
    ) as client:
        response = await client.get(
            f"/api/v1/fail/{mode}?q=private/query",
            headers={"X-Request-Id": "req-check-40", "Origin": ORIGIN},
        )
    out, err = capsys.readouterr()
    assert not err
    rid = _assert_error(response, 500, "INTERNAL_ERROR", "服务内部错误，请稍后重试", out)
    assert rid == "req-check-40"
    trace = error_app.state.trace
    assert UUID(trace).version == 4
    (line,) = out.splitlines()
    expected = {
        "service": "backend",
        "operation": "api_internal_error",
        "request_id": rid,
        "trace_id": trace,
        "error_code": "INTERNAL_ERROR",
        "status_code": 500,
    }
    if fmt == "json":
        record = json.loads(line)
        timestamp = record.pop("timestamp")
        assert record == {"level": "error", **expected}
    else:
        timestamp, rest = line.split(maxsplit=1)
        level, fields = rest.split("]", 1)
        assert level.rstrip() == "[error"
        assert sorted(fields.split()) == sorted(f"{k}={v}" for k, v in expected.items())
    assert datetime.fromisoformat(timestamp).utcoffset() == timedelta(0)


async def test_critical_threshold_keeps_required_server_error(error_app, capsys):
    configure_logging(level="CRITICAL", fmt="json")
    # 普通错误仍遵守配置，管理 API 的 500 必须能用请求编号定位。
    get_logger().error("backend_started")
    assert capsys.readouterr() == ("", "")
    async with AsyncClient(
        transport=ASGITransport(app=error_app), base_url="http://test"
    ) as client:
        response = await client.get("/api/v1/fail/exception", headers={"Origin": ORIGIN})
    out, err = capsys.readouterr()
    assert not err
    rid = _assert_error(response, 500, "INTERNAL_ERROR", "服务内部错误，请稍后重试", out)
    record = json.loads(out)
    assert record["operation"] == "api_internal_error"
    assert record["level"] == "critical"
    assert record["request_id"] == rid and UUID(rid).version == 4
    assert record["trace_id"] == error_app.state.trace


async def test_cancellation_is_not_an_internal_error(error_app, capsys):
    configure_logging(fmt="json")
    async with AsyncClient(
        transport=ASGITransport(app=error_app), base_url="http://test"
    ) as client:
        with pytest.raises(asyncio.CancelledError):
            await client.get("/api/v1/fail/cancel")
    assert capsys.readouterr() == ("", "")
    assert (request_id_ctx.get(), trace_id_ctx.get()) == (None, None)


async def test_started_stream_never_gets_a_second_response(error_app, capsys):
    configure_logging(fmt="json")

    @error_app.get("/api/v1/stream")
    async def stream():
        async def chunks():
            yield b"first"
            raise RuntimeError("private/exception")

        return StreamingResponse(chunks())

    messages = []

    async def receive():
        await asyncio.Event().wait()

    async def send(message):
        messages.append(message)

    scope = {
        "type": "http",
        "asgi": {"spec_version": "2.4"},
        "method": "GET",
        "path": "/api/v1/stream",
        "headers": [],
        "query_string": b"",
        "scheme": "http",
    }
    async with asyncio.timeout(3):
        with pytest.raises(RuntimeError) as caught:
            await error_app(scope, receive, send)
    assert "private/exception" not in str(caught.value)
    assert [m["type"] for m in messages] == ["http.response.start", "http.response.body"]
    assert messages[0]["status"] == 200 and messages[1]["body"] == b"first"
    out, err = capsys.readouterr()
    assert not err
    record = json.loads(out)
    assert record["operation"] == "api_response_interrupted"
    assert record["request_id"] == dict(messages[0]["headers"])[b"x-request-id"].decode()
    assert UUID(record["trace_id"]).version == 4
    assert "private/exception" not in out
    assert "status_code" not in record
    assert (request_id_ctx.get(), trace_id_ctx.get()) == (None, None)


async def test_test_routes_are_absent_from_fresh_app(client):
    assert (await client.get("/api/v1/fail/exception")).status_code == 404
    assert (await client.post("/api/v1/check/private-path")).status_code == 404
    assert (await client.get("/api/v1/stream")).status_code == 404
    assert (await client.post("/api/v1/detail")).status_code == 404


class DeviceType(StrEnum):
    FIREWALL = "firewall"
    WAF = "waf"


class SampleDevice(BaseModel):
    device_type: DeviceType = Field(alias="deviceType")


@pytest.fixture
def detail_app(error_app):
    # 用临时路由走 FastAPI 的真实校验流程，不向正式应用注册业务接口。
    @error_app.post("/api/v1/detail")
    async def detail(payload: SampleDevice, deviceType: Literal["firewall"] = "firewall"):
        return {"ok": True}

    return error_app


async def test_only_registered_validation_detail_is_visible(detail_app, capsys):
    configure_logging(fmt="json")
    get_logger().info("backend_started")
    assert json.loads(capsys.readouterr().out)["operation"] == "backend_started"
    headers = {"X-Request-Id": "req-detail", "Origin": ORIGIN}
    async with AsyncClient(
        transport=ASGITransport(app=detail_app), base_url="http://test", headers=headers
    ) as client:
        response = await client.post("/api/v1/detail", json={"deviceType": "private/body"})
        out, err = capsys.readouterr()
        assert err == ""
        _assert_no_markers(response, out)
        assert "private" not in out + str(response.headers.raw) + response.text
        assert response.status_code == 400
        assert response.headers["X-Request-Id"] == "req-detail"
        assert response.json() == {
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "字段 deviceType 取值不在允许范围",
                "details": [{"field": "deviceType", "reason": "not_in_enum"}],
            },
            "meta": {"requestId": "req-detail"},
        }
        # 同名查询参数和缺失字段都不能误报为请求体枚举值错误。
        for params, body in [
            ({"deviceType": "private/query"}, {"deviceType": "firewall"}),
            ({}, {"private/body": "private/body"}),
        ]:
            generic = await client.post("/api/v1/detail", params=params, json=body)
            out, err = capsys.readouterr()
            assert not err
            _assert_error(generic, 400, "VALIDATION_ERROR", "请求参数不符合要求", out)


async def test_failed_detail_filter_preserves_400(detail_app, monkeypatch, capsys):
    configure_logging(fmt="json")
    calls = []

    def broken_errors(self):
        calls.append("errors")
        raise RuntimeError("private/detail")

    async with AsyncClient(
        transport=ASGITransport(app=detail_app),
        base_url="http://test",
        headers={"X-Request-Id": "req-detail", "Origin": ORIGIN},
    ) as client:
        with monkeypatch.context() as patch:
            patch.setattr(RequestValidationError, "errors", broken_errors)
            response = await client.post("/api/v1/detail", json={"deviceType": "private/body"})
        recovered = await client.post("/api/v1/detail", json={"deviceType": "private/body"})
    out, err = capsys.readouterr()
    assert not err
    assert calls == ["errors"]
    rid = _assert_error(response, 400, "VALIDATION_ERROR", "请求参数不符合要求", out)
    assert rid == "req-detail"
    assert recovered.status_code == 400
    _assert_no_markers(recovered, out)
    assert recovered.json()["error"]["details"] == [
        {"field": "deviceType", "reason": "not_in_enum"}
    ]


async def test_log_filter_failure_does_not_change_500(error_app, monkeypatch, capsys):
    configure_logging(fmt="json")
    calls = []

    def broken_record(*args):
        calls.append("record")
        raise RuntimeError("private/detail")

    monkeypatch.setattr(app_logging, "_safe_record", broken_record)
    async with AsyncClient(
        transport=ASGITransport(app=error_app), base_url="http://test"
    ) as client:
        response = await client.get(
            "/api/v1/fail/exception", headers={"Origin": ORIGIN, "X-Request-Id": "req-error"}
        )
    out, err = capsys.readouterr()
    assert err == ""
    assert calls == ["record"]
    assert (
        _assert_error(response, 500, "INTERNAL_ERROR", "服务内部错误，请稍后重试", out)
        == "req-error"
    )
    (line,) = out.splitlines()
    record = json.loads(line)
    assert datetime.fromisoformat(record.pop("timestamp")).utcoffset() == timedelta(0)
    assert record == {
        "operation": "log_sanitization_failed",
        "level": "error",
        "service": "backend",
        "trace_id": error_app.state.trace,
    }
