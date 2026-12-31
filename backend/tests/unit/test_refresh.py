"""首发随机值、摘要和敏感字段的服务边界。真实写入见 test_pg_login。"""

import base64
import secrets
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.services import refresh
from app.services.login import SignedIn

pytestmark = pytest.mark.unit


async def test_initial_refresh_storage_and_entropy(monkeypatch):
    insert = AsyncMock()
    monkeypatch.setattr(refresh, "insert_initial", insert)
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
    monkeypatch.setattr(refresh, "insert_initial", insert)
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
