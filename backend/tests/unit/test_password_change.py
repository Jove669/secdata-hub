"""本人改密的输入、等待期间的凭证变化、异常与审计边界。"""

import asyncio
import secrets
import traceback
from dataclasses import replace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from argon2.exceptions import VerifyMismatchError
from pydantic import SecretBytes, SecretStr
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.logging import configure_logging
from app.repositories.password_change import Snapshot
from app.services import access, audit
from app.services import password_change as service
from app.services.audit import PasswordOutcome
from app.services.password_policy import eligible

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("size,expected", [(14, False), (15, True), (128, True), (129, False)])
def test_policy_length(size, expected):
    assert eligible("lin", "Aa7" + "界" * (size - 3)) is expected


def test_policy_categories():
    assert eligible("lin", "a!３" + "界" * 12)
    assert not eligible("lin", "a ３" + "界" * 12)
    assert not eligible("lin", "a!３" + "界" * 12 + chr(0xD800))
    assert not eligible("USER1234567890!", "User1234567890!")


def test_invalid_inputs_before_hash():
    state = Snapshot(uuid4(), "lin", "invalid", 1, "active", False)
    same = SecretStr("Aa7!" + secrets.token_urlsafe(24))
    assert eligible(state.username, same.get_secret_value())
    for old, new in (
        (same, same),
        (SecretStr(""), same),
        (same, SecretStr("")),
        (SecretStr(chr(0xD800)), same),
    ):
        assert service._prepare(state, old, new) is PasswordOutcome.INVALID


def test_password_values_and_random_salt():
    # 允许短的历史口令，不能把新策略套到旧密码上。
    old = SecretStr(secrets.token_hex(4))
    state = Snapshot(
        uuid4(), "old name", service._HASHER.hash(old.get_secret_value()), 1, "active", False
    )
    new = SecretStr(" Aa7!" + secrets.token_urlsafe(24) + " ")
    first, second = (service._prepare(state, old, new) for _ in range(2))
    assert first != second and state.password_hash not in repr(state)
    assert service._HASHER.verify(first.get_secret_value(), new.get_secret_value())
    with pytest.raises(VerifyMismatchError):
        service._HASHER.verify(first.get_secret_value(), new.get_secret_value().strip())


@pytest.mark.parametrize(
    "change",
    [
        {"username": "different"},
        {"status": "disabled"},
        {"must_change_password": True},
        {"auth_version": 2},
        {"password_hash": "changed"},
        None,
        {},
    ],
)
async def test_recheck_under_lock(monkeypatch, change):
    state = Snapshot(uuid4(), "lin", "hash", 1, "active", False)
    identity = access.Identity(state.id, 1, False)
    secret = SecretBytes(secrets.token_bytes(32))
    monkeypatch.setattr(access, "time", lambda: 1000)
    token = access.issue_access(identity, secret)

    async def read(session, user_id, *, lock):
        assert lock and user_id == state.id
        if change == {}:
            monkeypatch.setattr(access, "time", lambda: 1900)
        return replace(state, **change) if change is not None else None

    monkeypatch.setattr(service.store, "read_user", read)
    save = AsyncMock()
    monkeypatch.setattr(service.store, "replace_password", save)
    async with async_sessionmaker().begin() as session:
        result = await service._apply(
            session, identity, token, secret, state, SecretStr("prepared")
        )
    assert result is (PasswordOutcome.EXPIRED if change == {} else PasswordOutcome.REVOKED)
    save.assert_not_awaited()


@pytest.mark.parametrize("fmt", ["console", "json"])
async def test_outage_and_cancellation(monkeypatch, restore_logging, capsys, fmt):
    configure_logging(level="CRITICAL", fmt=fmt)
    private = secrets.token_urlsafe(24)
    verify = AsyncMock(side_effect=RuntimeError(private))
    record = AsyncMock()
    monkeypatch.setattr(service, "authenticate", verify)
    monkeypatch.setattr(service, "record_password_change", record)
    marker = SecretStr(private)

    async def call():
        await service.change_password(
            async_sessionmaker(),
            token=marker,
            secret=SecretBytes(secrets.token_bytes(32)),
            old_password=marker,
            new_password=marker,
        )

    with pytest.raises(service.PasswordChangeError, match="^DEPENDENCY_UNAVAILABLE$") as exc:
        await call()
    output = capsys.readouterr()
    assert "password_change_unavailable" in output.out
    assert private not in output.out + output.err + "".join(traceback.format_exception(exc.value))
    record.assert_awaited_once()
    assert record.await_args.kwargs == {"user_id": None, "outcome": PasswordOutcome.UNAVAILABLE}
    record.reset_mock()
    verify.side_effect = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        await call()
    record.assert_not_awaited()


async def test_audit_requires_actor_and_fixed_reason(monkeypatch):
    insert = AsyncMock()
    monkeypatch.setattr(audit, "insert_password_change", insert)
    async with async_sessionmaker().begin() as session:
        for outcome in (
            PasswordOutcome.CHANGED,
            PasswordOutcome.INVALID,
            PasswordOutcome.WRONG,
            "arbitrary",
        ):
            with pytest.raises(audit.AuditWriteError):
                await audit.record_password_change(session, outcome=outcome, user_id=None)
    insert.assert_not_awaited()
