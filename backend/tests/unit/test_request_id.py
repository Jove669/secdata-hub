"""TC-LOG-003：只测试到达 FastAPI 的 HTTP 请求，不启动网络服务。"""

import json
from base64 import b64encode
from io import StringIO
from urllib.parse import quote
from uuid import UUID

import pytest
import structlog
from fastapi import Request
from httpx import ASGITransport, AsyncClient

from app.core.logging import _add_request_id, request_id_ctx
from app.main import _resolve_request_id, create_app

pytestmark = pytest.mark.unit


def _assert_generated(value: str) -> None:
    parsed = UUID(value)
    assert str(parsed) == value
    assert parsed.version == 4


@pytest.mark.parametrize(
    "value",
    ["req-a", "req-abc-123", "req-" + "Z" * 60, "A124DCBA-1234-4ABC-B567-ABCDEF012345"],
)
async def test_valid_id_is_preserved(client: AsyncClient, value: str) -> None:
    response = await client.get("/healthz", headers={"x-request-id": value})
    assert response.status_code == 200
    assert response.headers.get_list("X-Request-Id") == [value]


@pytest.mark.parametrize(
    "values",
    [
        [],
        [b""],
        [b" \t"],
        [b" req-left"],
        [b"req-right "],
        [b"req-one", b"req-two"],
        [b"req-same", b"req-same"],
        [b"req-one,req-two"],
        [b"req-" + b"a" * 61],
        [b"req-bad\n"],
        [b"req-\xff"],
        [b"req-"],
        [b"req-a--b"],
        [b"req-a-"],
        [b"REQ-abc"],
        [b"0123456789abcdef0123456789abcdef"],
        [b"01234567-89ab-cdef-0123-456789abcdeg"],
    ],
)
async def test_missing_or_invalid_id_is_replaced(client: AsyncClient, values: list[bytes]) -> None:
    headers = [(b"X-Request-Id", value) for value in values]
    response = await client.get("/healthz", headers=headers)
    assert response.status_code == 200
    (rid,) = response.headers.get_list("X-Request-Id")
    _assert_generated(rid)
    assert rid.encode() not in values


@pytest.mark.parametrize(("path", "status"), [("/missing", 404), ("/readyz", 503)])
async def test_error_response_has_fresh_id(client: AsyncClient, path: str, status: int) -> None:
    first = await client.get(path)
    second = await client.get(path)
    assert first.status_code == second.status_code == status
    for response in (first, second):
        _assert_generated(response.headers["X-Request-Id"])
    assert first.headers["X-Request-Id"] != second.headers["X-Request-Id"]


@pytest.mark.parametrize("allowed", [True, False])
async def test_preflight_has_request_id(monkeypatch, allowed: bool) -> None:
    origin = "https://allowed.invalid"
    monkeypatch.setenv("CORS_ALLOW_ORIGINS", origin)
    headers = {
        "Origin": origin if allowed else "https://other.invalid",
        "Access-Control-Request-Method": "GET",
    }
    async with AsyncClient(transport=ASGITransport(app=create_app()), base_url="http://test") as c:
        response = await c.options("/healthz", headers=headers)
    assert response.status_code == (200 if allowed else 400)
    assert response.headers.get("access-control-allow-origin") == (origin if allowed else None)
    _assert_generated(response.headers["X-Request-Id"])


@pytest.mark.parametrize("as_json", [True, False])
@pytest.mark.parametrize("values", [["req-test/36"], ["req-duplicate-36", "req-duplicate-36"]])
async def test_only_effective_id_reaches_route_and_log(as_json: bool, values: list[str]) -> None:
    """用测试专用路由和独立日志输出检查应用内的编号，不改全局日志配置。"""
    app = create_app()
    output = StringIO()
    renderer = (
        structlog.processors.JSONRenderer()
        if as_json
        else structlog.dev.ConsoleRenderer(colors=False)
    )
    log = structlog.wrap_logger(
        structlog.PrintLogger(file=output), processors=[_add_request_id, renderer]
    )

    @app.get("/check-id")
    async def check_id(request: Request):
        log.info("probe_request")
        return {"headers": request.headers.getlist("X-Request-Id"), "context": request_id_ctx.get()}

    headers = [("X-Request-Id", value) for value in values]
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/check-id", headers=headers)
    assert response.status_code == 200
    rid = response.headers["X-Request-Id"]
    _assert_generated(rid)
    assert response.json() == {"headers": [rid], "context": rid}
    assert request_id_ctx.get() is None
    record = output.getvalue()
    assert "probe_request" in record
    if as_json:
        assert json.loads(record)["request_id"] == rid
    else:
        assert f"request_id={rid}" in record
    marker = values[0]
    for variant in (
        marker,
        marker.replace("/", "\\/"),
        quote(marker, safe=""),
        b64encode(marker.encode()).decode(),
    ):
        assert variant not in str(response.headers)
        assert variant not in response.text
        assert variant not in record


def test_replacement_updates_cached_headers() -> None:
    request = Request({"type": "http", "headers": [(b"x-request-id", b"invalid")]})
    cached = request.headers
    rid = _resolve_request_id(request)
    _assert_generated(rid)
    assert cached.getlist("X-Request-Id") == [rid]


async def test_cross_origin_response_exposes_request_id(monkeypatch) -> None:
    origin = "https://allowed.invalid"
    monkeypatch.setenv("CORS_ALLOW_ORIGINS", origin)
    headers = {"Origin": origin, "X-Request-Id": "req-vue-36"}
    async with AsyncClient(transport=ASGITransport(app=create_app()), base_url="http://test") as c:
        response = await c.get("/healthz", headers=headers)
    assert response.status_code == 200
    assert response.headers["Access-Control-Allow-Origin"] == origin
    assert "x-request-id" in response.headers["Access-Control-Expose-Headers"].lower().split(", ")
    assert response.headers["X-Request-Id"] == "req-vue-36"
