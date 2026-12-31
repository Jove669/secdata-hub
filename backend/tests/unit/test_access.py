"""P1-04 使用真实签名和临时密钥。数据库可见性另见 test_pg_login。"""

import asyncio
import secrets
import traceback
from unittest.mock import AsyncMock
from uuid import uuid4

import jwt
import pytest
from pydantic import SecretBytes, SecretStr
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.repositories.access import AccessState
from app.services import access
from app.services.access import AccessError, Action, Identity, authenticate, issue_access

pytestmark = pytest.mark.unit


@pytest.fixture
def key():
    return SecretBytes(secrets.token_bytes(32))


@pytest.fixture
def payload(monkeypatch):
    monkeypatch.setattr(access, "time", lambda: 2000000000)
    return dict(sub=str(uuid4()), iat=2000000000, exp=2000000900, auth_version=1, purpose="access")


def _signed(payload, key):
    return SecretStr(jwt.encode(payload, key.get_secret_value(), algorithm="HS256"))


@pytest.mark.parametrize("restricted", [True, False])
async def test_issued_claims_and_deadline(monkeypatch, key, payload, restricted):
    identity = Identity(uuid4(), 1, restricted)
    token = issue_access(identity, key)
    claims = jwt.decode(
        token.get_secret_value(),
        key.get_secret_value(),
        algorithms=["HS256"],
        options={"verify_iat": False, "verify_exp": False},
    )
    assert claims == dict(
        payload, sub=str(identity.user_id), purpose="password_change" if restricted else "access"
    )
    read = AsyncMock(return_value=AccessState("active", 1, restricted))
    monkeypatch.setattr(access, "read_state", read)
    monkeypatch.setattr(access, "time", lambda: payload["exp"] - 1)
    assert await authenticate(async_sessionmaker(), token, key, Action.ME) == identity
    monkeypatch.setattr(access, "time", lambda: payload["exp"])
    with pytest.raises(AccessError, match="^AUTH_TOKEN_EXPIRED$"):
        await authenticate(async_sessionmaker(), token, key, Action.ME)
    read.assert_awaited_once()


@pytest.mark.parametrize("field", ["sub", "purpose", "auth_version", "iat", "exp"])
async def test_missing_claim_is_revoked(key, payload, field):
    del payload[field]
    with pytest.raises(AccessError, match="^AUTH_TOKEN_REVOKED$"):
        await authenticate(None, _signed(payload, key), key, Action.ME)


@pytest.mark.parametrize(
    "change",
    [
        {"purpose": "refresh"},
        {"auth_version": True},
        {"auth_version": 0},
        {"auth_version": "1"},
        {"sub": "not-an-id"},
        {"iat": True, "exp": 901},
        {"exp": 2000000900.0},
        {"iat": 2000000001, "exp": 2000000901},
        {"exp": 2000000901},
        {"iat": 100, "exp": 1000, "purpose": "invalid"},
        {"isPlatformAdmin": True},
    ],
)
async def test_invalid_signed_claims_never_reach_store(key, payload, change):
    with pytest.raises(AccessError, match="^AUTH_TOKEN_REVOKED$"):
        await authenticate(None, _signed(payload | change, key), key, Action.ME)


async def test_invalid_signature_and_input_hidden(key, payload):
    token = _signed(payload, key)
    other = SecretBytes(secrets.token_bytes(32))
    for value in (token, SecretStr("bad-input"), SecretStr("")):
        with pytest.raises(AccessError, match="^AUTH_TOKEN_REVOKED$") as caught:
            await authenticate(None, value, other, Action.ME)
        message = "".join(traceback.format_exception(caught.value))
        assert token.get_secret_value() not in message and "bad-input" not in message
    with pytest.raises(AccessError, match="^AUTH_REQUIRED$"):
        await authenticate(None, None, key, Action.ME)


async def test_short_key_rejected(key, payload):
    short = SecretBytes(secrets.token_bytes(31))
    with pytest.raises(AccessError, match="^DEPENDENCY_UNAVAILABLE$"):
        issue_access(Identity(uuid4(), 1, False), short)
    with pytest.raises(AccessError, match="^DEPENDENCY_UNAVAILABLE$"):
        await authenticate(None, _signed(payload, key), short, Action.ME)


@pytest.mark.parametrize(
    "state",
    [
        None,
        AccessState("locked", 1, False),
        AccessState("disabled", 1, False),
        AccessState("active", 2, False),
        AccessState("active", 1, True),
    ],
)
async def test_ineligible_state(monkeypatch, key, payload, state):
    monkeypatch.setattr(access, "read_state", AsyncMock(return_value=state))
    with pytest.raises(AccessError, match="^AUTH_TOKEN_REVOKED$"):
        await authenticate(async_sessionmaker(), _signed(payload, key), key, Action.ME)


async def test_cancellation_propagates(monkeypatch, key, payload):
    monkeypatch.setattr(access, "read_state", AsyncMock(side_effect=asyncio.CancelledError))
    with pytest.raises(asyncio.CancelledError):
        await authenticate(async_sessionmaker(), _signed(payload, key), key, Action.ME)


async def test_invalid_verification_key_is_not_user_error(key, payload, monkeypatch):
    marker = secrets.token_hex(16)
    read = AsyncMock()
    monkeypatch.setattr(access, "read_state", read)

    def reject(*args, **kwargs):
        raise jwt.exceptions.InvalidKeyError(marker)

    monkeypatch.setattr(jwt, "decode_complete", reject)
    with pytest.raises(AccessError, match="^DEPENDENCY_UNAVAILABLE$") as exc:
        await authenticate(async_sessionmaker(), _signed(payload, key), key, Action.ME)
    assert marker not in "".join(traceback.format_exception(exc.value))
    read.assert_not_awaited()


async def test_restricted_token_never_upgrades(key, payload, monkeypatch):
    # 同一受限凭证访问业务时，当前账户的标记变化必须先于白名单判断。
    token = _signed(payload | {"purpose": "password_change"}, key)
    read = AsyncMock(side_effect=[AccessState("active", 1, True), AccessState("active", 1, False)])
    monkeypatch.setattr(access, "read_state", read)
    with pytest.raises(AccessError, match="^PASSWORD_CHANGE_REQUIRED$"):
        await authenticate(async_sessionmaker(), token, key, Action.BUSINESS)
    with pytest.raises(AccessError, match="^AUTH_TOKEN_REVOKED$"):
        await authenticate(async_sessionmaker(), token, key, Action.BUSINESS)
