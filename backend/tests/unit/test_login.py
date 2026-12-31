"""服务边界。提交可见性、并发与撤销由 test_pg_login 在 PostgreSQL 验证。"""

import asyncio
import secrets
import threading
import traceback
from dataclasses import replace
from unittest.mock import AsyncMock, Mock
from uuid import UUID

import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.logging import configure_logging
from app.repositories.login import Account
from app.services import login
from app.services.audit import LoginOutcome

pytestmark = pytest.mark.unit
ACCOUNT = Account(UUID(int=61), "private-marker", 1, "active", 4, True)


@pytest.mark.parametrize("matched", [True, False])
@pytest.mark.parametrize("change", [{"password_hash": "changed"}, {"auth_version": 2}])
async def test_stale_verification_cannot_change_account(monkeypatch, change, matched):
    writes = AsyncMock()
    monkeypatch.setattr(login, "store", writes)
    outcome = await login._decide(None, replace(ACCOUNT, **change), ACCOUNT, matched)
    assert outcome is LoginOutcome.INVALID_CREDENTIALS
    assert not writes.mock_calls


async def test_missing_account_cost_runs_off_loop(monkeypatch):
    threads = []
    hasher = Mock()
    hasher.hash.side_effect = lambda value: threads.append(threading.get_ident())
    monkeypatch.setattr(login, "_HASHER", hasher)
    monkeypatch.setattr(login.store, "read_account", AsyncMock(return_value=None))
    audit = AsyncMock()
    monkeypatch.setattr(login, "record_login", audit)
    result = await login.login(async_sessionmaker(), "absent", SecretStr("private-marker"))
    assert result is LoginOutcome.INVALID_CREDENTIALS
    assert len(threads) == 1 and threads[0] != threading.get_ident()
    assert audit.await_args.kwargs == {"outcome": result, "user_id": None}


async def test_disappearing_target_cannot_authenticate(monkeypatch):
    monkeypatch.setattr(login.store, "read_account", AsyncMock(side_effect=[ACCOUNT, None]))
    monkeypatch.setattr(login, "_verify", Mock(return_value=True))
    audit = AsyncMock()
    monkeypatch.setattr(login, "record_login", audit)
    result = await login.login(async_sessionmaker(), "lin", SecretStr("private-marker"))
    assert result is LoginOutcome.INVALID_CREDENTIALS
    assert audit.await_args.kwargs == {"outcome": result, "user_id": None}


async def test_storage_error_and_alert_have_no_input(monkeypatch):
    log = AsyncMock()
    log.is_enabled_for = Mock(return_value=True)
    monkeypatch.setattr(login, "get_logger", lambda: log)
    marker = secrets.token_hex(16)
    read = AsyncMock(side_effect=OSError(marker))
    monkeypatch.setattr(login.store, "read_account", read)
    with pytest.raises(login.LoginUnavailable) as exc:
        await login.login(async_sessionmaker(), "lin", SecretStr(marker))
    assert "private-marker" not in repr(ACCOUNT)
    assert marker not in "".join(traceback.format_exception(exc.value))
    log.aerror.assert_awaited_once_with("login_unavailable")
    log.ainfo.assert_not_awaited()
    read.assert_awaited_once()


async def test_cancellation_is_not_rejection(monkeypatch):
    monkeypatch.setattr(login.store, "read_account", AsyncMock(side_effect=asyncio.CancelledError))
    audit = AsyncMock()
    monkeypatch.setattr(login, "record_login", audit)
    with pytest.raises(asyncio.CancelledError):
        await login.login(async_sessionmaker(), "lin", SecretStr("private-marker"))
    audit.assert_not_awaited()


async def test_critical_threshold_still_reports_failure(monkeypatch, restore_logging, capsys):
    configure_logging(level="CRITICAL", fmt="json")
    monkeypatch.setattr(
        login.store, "read_account", AsyncMock(side_effect=OSError("private-marker"))
    )
    with pytest.raises(login.LoginUnavailable):
        await login.login(async_sessionmaker(), "lin", SecretStr("private-marker"))
    output = capsys.readouterr().out
    assert "login_unavailable" in output and "private-marker" not in output


def test_unexpected_profile_rejected_before_work(monkeypatch):
    hasher = Mock()
    hasher.check_needs_rehash.return_value = True
    monkeypatch.setattr(login, "_HASHER", hasher)
    with pytest.raises(login.LoginUnavailable):
        login._verify(ACCOUNT, SecretStr("private-marker"))
    hasher.verify.assert_not_called()
