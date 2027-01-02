"""首批权限依赖的入口边界与安全错误。"""

import asyncio
import secrets
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import Request
from pydantic import SecretBytes

from app.api.v1 import permissions as api
from app.services.authorization import Operation, ScopeError

pytestmark = pytest.mark.unit


def _request(*headers, raw=b""):
    return Request(
        {
            "type": "http",
            "headers": [(b"authorization", v) for v in headers],
            "method": "PATCH",
            "route": SimpleNamespace(path="/api/v1/tenants/{tenantId}"),
        },
        AsyncMock(return_value={"type": "http.request", "body": raw}),
    )


@pytest.mark.parametrize(
    "headers",
    [
        (b"Bearer a.b.c", b"Bearer a.b.c"),
        (b"Bearer a.b.c,other",),
        (b"Basic a.b.c",),
        (b"Bearer a.b.c\t",),
        (b"Bearer a.b.",),
    ],
)
def test_malformed_bearer_never_selects_one(headers):
    assert api._bearer(_request(*headers)).get_secret_value() == ""


def test_bearer_missing_and_single():
    assert api._bearer(_request()) is None
    assert api._bearer(_request(b"bearer a.b.c")).get_secret_value() == "a.b.c"


@pytest.mark.parametrize(
    "raw", [b'{"x":{"tenantId":1},"x":null}', b'{"x":[{"a":1,"a":2}]}', b"{", b"\xff"]
)
async def test_body_rejects_lossy_input(raw):
    with pytest.raises(ScopeError, match="^VALIDATION_ERROR$"):
        await api._body(_request(raw=raw))


async def test_read_permission_on_patch_fails_closed(monkeypatch):
    alert = AsyncMock(side_effect=RuntimeError("private-marker"))
    monkeypatch.setattr(api, "_record_failure", alert)
    handle = AsyncMock()
    factory = AsyncMock()
    dependency = api.require_permission(
        Operation.TENANT_READ,
        factory=factory,
        secret=SecretBytes(secrets.token_bytes(32)),
        handle=handle,
    )
    result = await dependency(_request())
    assert result.status_code == 503
    assert b"private-marker" not in result.body
    alert.assert_awaited_once_with("permission_unavailable")
    factory.assert_not_called()
    handle.assert_not_called()


async def test_body_cancellation_propagates():
    request = Request({"type": "http"}, AsyncMock(side_effect=asyncio.CancelledError()))
    with pytest.raises(asyncio.CancelledError):
        await api._body(request)
