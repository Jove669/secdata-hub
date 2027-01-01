"""退出分支的输入、告警和取消边界。撤销与原子性另见真实库用例。"""

import asyncio
import secrets
import traceback
from ipaddress import ip_address
from unittest.mock import AsyncMock

import pytest
from pydantic import SecretBytes, SecretStr
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.logging import configure_logging
from app.services import audit, logout
from app.services.access import AccessError, Action
from app.services.audit import LogoutOutcome

pytestmark = pytest.mark.unit


async def _call(cookie, bearer, **checks):
    await logout.logout(
        async_sessionmaker(),
        cookie=cookie,
        bearer=bearer,
        secret=SecretBytes(secrets.token_bytes(32)),
        peer_ip=ip_address("192.0.2.2"),
        user_agent="private-marker",
        **checks,
    )


@pytest.mark.parametrize(
    "checks",
    [
        {},
        {"origin_valid": True},
        {"csrf_valid": True},
        {"origin_valid": 1, "csrf_valid": True},
        {"origin_valid": True, "csrf_valid": "true"},
    ],
)
async def test_cookie_denied_before_any_auth(monkeypatch, checks):
    # 即使有可用 Bearer，也不能在来源或 CSRF 未核验时解析 Cookie、查询用户。
    authenticate = AsyncMock()
    lock = AsyncMock()
    record = AsyncMock()
    monkeypatch.setattr(logout, "authenticate", authenticate)
    monkeypatch.setattr(logout, "lock_record", lock)
    monkeypatch.setattr(logout, "record_logout", record)
    with pytest.raises(logout.LogoutError, match="^CSRF_TOKEN_INVALID$"):
        await _call(SecretStr(secrets.token_urlsafe(32)), SecretStr("private-marker"), **checks)
    authenticate.assert_not_awaited()
    lock.assert_not_awaited()
    record.assert_awaited_once()
    assert record.await_args.kwargs == {"outcome": LogoutOutcome.CSRF, "user_id": None}


@pytest.mark.parametrize("code", ["AUTH_TOKEN_EXPIRED", "AUTH_TOKEN_REVOKED"])
async def test_unverified_bearer_does_not_supply_actor(monkeypatch, code):
    authenticate = AsyncMock(side_effect=AccessError(code))
    record = AsyncMock()
    monkeypatch.setattr(logout, "authenticate", authenticate)
    monkeypatch.setattr(logout, "record_logout", record)
    assert await _call(None, SecretStr("private-marker")) is None
    assert authenticate.await_args.args[-1] is Action.LOGOUT_WITHOUT_COOKIE
    assert record.await_args.kwargs == {"outcome": LogoutOutcome.UNCHANGED, "user_id": None}


@pytest.mark.parametrize("fmt", ["console", "json"])
async def test_auth_outage_is_not_success(monkeypatch, restore_logging, capsys, fmt):
    configure_logging(level="CRITICAL", fmt=fmt)
    verify = AsyncMock(side_effect=AccessError("DEPENDENCY_UNAVAILABLE"))
    record = AsyncMock()
    monkeypatch.setattr(logout, "authenticate", verify)
    monkeypatch.setattr(logout, "record_logout", record)
    marker = SecretStr("private-marker")
    with pytest.raises(logout.LogoutError, match="^DEPENDENCY_UNAVAILABLE$") as exc:
        await _call(None, marker)
    output = capsys.readouterr().out
    assert "logout_unavailable" in output
    assert "private-marker" not in output + "".join(traceback.format_exception(exc.value))
    record.assert_awaited_once()
    assert record.await_args.kwargs == {"outcome": LogoutOutcome.UNAVAILABLE, "user_id": None}
    record.reset_mock()
    verify.side_effect = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        await _call(None, marker)
    record.assert_not_awaited()


async def test_untrusted_peer_fails_before_cookie_lookup(monkeypatch):
    lookup = AsyncMock()
    monkeypatch.setattr(logout, "lock_record", lookup)
    with pytest.raises(logout.LogoutError, match="^DEPENDENCY_UNAVAILABLE$"):
        await logout.logout(
            async_sessionmaker(),
            cookie=SecretStr(secrets.token_urlsafe(32)),
            bearer=None,
            secret=SecretBytes(secrets.token_bytes(32)),
            peer_ip=ip_address("fe80::1%private-marker"),
            user_agent=None,
            origin_valid=True,
            csrf_valid=True,
        )
    lookup.assert_not_awaited()


async def test_logout_audit_requires_verified_identity(monkeypatch):
    insert = AsyncMock()
    monkeypatch.setattr(audit, "insert_logout", insert)
    async with async_sessionmaker().begin() as session:
        for outcome in (LogoutOutcome.CURRENT, LogoutOutcome.BEARER, "private-marker"):
            with pytest.raises(audit.AuditWriteError):
                await audit.record_logout(session, outcome=outcome, user_id=None)
    insert.assert_not_awaited()
