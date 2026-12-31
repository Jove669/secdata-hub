"""首发随机值、摘要和敏感字段的服务边界。真实写入见 test_pg_login。"""

import asyncio
import base64
import re
import secrets
import traceback
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from ipaddress import ip_address
from pathlib import Path
from unittest.mock import AsyncMock, Mock
from uuid import UUID, uuid4

import pytest
from pydantic import SecretBytes, SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.logging import configure_logging
from app.services import audit, refresh
from app.services.login import SignedIn

pytestmark = pytest.mark.unit


async def test_initial_refresh_storage_and_entropy(monkeypatch):
    insert = AsyncMock()
    monkeypatch.setattr(refresh, "insert_record", insert)
    user_id = uuid4()
    start = datetime.now(UTC)
    async with AsyncSession() as session, session.begin():
        token = await refresh.issue_initial_refresh(session, user_id)
    end = datetime.now(UTC)
    insert.assert_awaited_once()
    values = insert.await_args.kwargs
    assert set(values) == {"user_id", "family_id", "digest", "issued_at", "expires_at"}
    assert values["user_id"] == user_id and isinstance(values["family_id"], UUID)
    assert values["family_id"].version == 4
    assert start <= values["issued_at"] <= end
    assert values["expires_at"] - values["issued_at"] == timedelta(days=7)
    raw = token.get_secret_value()
    size = len(base64.urlsafe_b64decode(raw + "="))
    assert size == 32
    correct = values["digest"] == sha256(raw.encode("ascii")).hexdigest()
    assert correct


async def test_refresh_requires_callers_transaction(monkeypatch):
    insert = AsyncMock()
    monkeypatch.setattr(refresh, "insert_record", insert)
    async with AsyncSession() as session:
        with pytest.raises(RuntimeError, match="有效事务"):
            await refresh.issue_initial_refresh(session, uuid4())
    insert.assert_not_awaited()


def test_signed_in_hides_both_secrets():
    access = SecretStr(secrets.token_urlsafe(32))
    refresh_token = SecretStr(secrets.token_urlsafe(32))
    result = SignedIn(uuid4(), 1, False, access, refresh_token)
    for value in (access, refresh_token):
        hidden = value.get_secret_value() not in repr(result)
        assert hidden


def test_no_refresh_grace_setting():
    # TC-AUTH-031 的命名检查只覆盖代码与部署配置，时序语义另由真实并发测试证明。
    root = Path(__file__).resolve().parents[3]
    files = list((root / "backend/app").rglob("*.py"))
    files.extend((root / "deploy").glob("*.yml"))
    files.extend((root / "deploy").glob("*.example"))
    assert (root / "backend/app/services/refresh.py") in files
    for path in files:
        assert not re.search(r"grace|宽限", path.read_text(encoding="utf8"), re.I), path.name


@pytest.mark.parametrize(
    "bad",
    [
        None,
        SecretStr(b"x" * 43),
        SecretStr(""),
        SecretStr("a" * 42),
        SecretStr("a" * 44),
        SecretStr("x" * 42 + "!"),
        SecretStr("x" * 42 + "中"),
    ],
)
async def test_malformed_refresh_never_queries(bad):
    factory = Mock()
    result = await refresh.rotate(
        factory,
        bad,
        secret=SecretBytes(secrets.token_bytes(32)),
        peer_ip=ip_address("192.0.2.1"),
        user_agent=None,
    )
    assert result is refresh.Rejected.INVALID
    factory.assert_not_called()


@pytest.mark.parametrize("fmt", ["json", "console"])
async def test_alerts_do_not_log_input(fmt, monkeypatch, restore_logging, capsys):
    configure_logging(level="CRITICAL", fmt=fmt)
    raw = SecretStr(secrets.token_urlsafe(32))
    failure = AsyncMock(side_effect=OSError("private-marker"))
    monkeypatch.setattr(refresh, "lock_record", failure)
    outage = AsyncMock()
    monkeypatch.setattr(refresh, "record_refresh_outage", outage)
    with pytest.raises(refresh.RefreshUnavailable) as exc:
        await refresh.rotate(
            async_sessionmaker(),
            raw,
            secret=SecretBytes(secrets.token_bytes(32)),
            peer_ip=ip_address("192.0.2.1"),
            user_agent="private-marker",
        )
    outage.assert_awaited_once()
    await refresh._alert("refresh_replay")
    output = capsys.readouterr().out
    assert "refresh_unavailable" in output and "refresh_replay" in output
    rendered = output + "".join(traceback.format_exception(exc.value))
    safe = all(
        value not in rendered
        for value in (
            "private-marker",
            raw.get_secret_value(),
            sha256(raw.get_secret_value().encode()).hexdigest(),
        )
    )
    assert safe
    failure.side_effect = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        await refresh.rotate(
            async_sessionmaker(),
            raw,
            secret=SecretBytes(secrets.token_bytes(32)),
            peer_ip=ip_address("192.0.2.1"),
            user_agent=None,
        )
    outage.assert_awaited_once()


async def test_replay_metadata_is_filtered(monkeypatch):
    insert = AsyncMock()
    monkeypatch.setattr(audit, "insert_refresh_failure", insert)
    peer = ip_address("192.0.2.1")
    async with AsyncSession() as session, session.begin():
        for value, expected in (
            (None, "absent"),
            ("", "other"),
            ("Chrome/123" + "x" * 512, "other"),
            ("private-marker", "other"),
            ("Chrome/120 Edg/120", "edge"),
        ):
            await audit.record_replay(
                session, user_id=uuid4(), family_id=uuid4(), peer_ip=peer, user_agent=value
            )
            assert insert.await_args.kwargs["agent"] == expected
            assert insert.await_args.kwargs["ip"] == peer
        for bad in (None, "192.0.2.1", ip_address("fe80::1%private-marker")):
            with pytest.raises(audit.AuditWriteError):
                await audit.record_replay(
                    session, user_id=uuid4(), family_id=uuid4(), peer_ip=bad, user_agent=None
                )
        assert insert.await_count == 5
