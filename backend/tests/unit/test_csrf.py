"""只构造 ASGI 请求头，不注册测试路由或开放网络端口。"""

import re
import secrets
import traceback
from ipaddress import ip_address
from unittest.mock import AsyncMock

import pytest
from fastapi import Request
from pydantic import SecretBytes, ValidationError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.v1 import csrf
from app.core.config import Settings
from app.services import refresh

pytestmark = pytest.mark.unit
SITE = "https://console.example"


def _settings(origins=SITE, env="test"):
    return Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://qa@localhost/test",
        app_env=env,
        allowed_origins=origins,
        cors_allow_origins="https://other.example",
    )


def _request(headers):
    return Request(
        {
            "type": "http",
            "method": "POST",
            "headers": [(key.encode(), value.encode("latin1")) for key, value in headers],
        }
    )


@pytest.mark.parametrize(
    "value",
    [
        "*",
        "null",
        "https://*.example",
        "https://user@console.example",
        "http://localhost:5173",
        SITE + "/",
        SITE + ":443",
        SITE + ":99999",
        SITE + "?next",
        "https://",
        "https://a\\b",
        SITE + "#",
    ],
)
def test_production_requires_serialized_https_origin(value):
    with pytest.raises(ValidationError):
        _settings(SITE + "," + value, "prod")


def test_separate_allowlist(monkeypatch):
    monkeypatch.setenv("ALLOWED_ORIGINS", " http://localhost:5173 , https://[::1]:8443 ")
    config = Settings(
        _env_file=None, app_env="dev", database_url="postgresql+asyncpg://qa@localhost/test"
    )
    assert config.csrf_origins == {"http://localhost:5173", "https://[::1]:8443"}
    assert not _settings("").csrf_origins
    assert _settings(SITE, "prod").csrf_origins == {SITE}


@pytest.mark.parametrize(
    "origin,expected",
    [
        (SITE, True),
        ("", False),
        ("null", False),
        ("http://console.example", False),
        (SITE + ":8443", False),
        (SITE + ".other.example", False),
        (SITE + "@other.example", False),
        (SITE + "/path", False),
        ("https://other.example", False),
        (SITE + ", " + SITE, False),
    ],
)
def test_present_origin_is_authoritative(origin, expected):
    request = _request(
        [
            ("origin", origin),
            ("referer", SITE + "/ui"),
            ("host", "console.example"),
            ("x-forwarded-host", "console.example"),
        ]
    )
    assert csrf._trusted_source(request, _settings().csrf_origins) is expected


@pytest.mark.parametrize(
    "ref,expected",
    [
        (SITE + "/ui?open=1", True),
        (SITE, True),
        (SITE + "?open=1", True),
        ("//console.example/path", False),
        (SITE + ".other.example/path", False),
        (SITE + ":8443/ui", False),
        (SITE + "@other.example/", False),
        ("https://user@console.example/", False),
        (SITE + "/\n", False),
        (SITE + "/a\\b", False),
        (SITE + "/page#section", False),
        (SITE + "/page,https://other.example", False),
    ],
)
def test_referer_only_when_origin_missing(ref, expected):
    assert csrf._trusted_source(_request([("referer", ref)]), _settings().csrf_origins) is expected


@pytest.mark.parametrize("name", ["origin", "referer"])
def test_duplicate_source_or_missing(name):
    config = _settings()
    assert not csrf._trusted_source(_request([(name, SITE)] * 2), config.csrf_origins)
    assert not csrf._trusted_source(_request([("host", "console.example")]), config.csrf_origins)


def test_independent_values_and_split_cookie_fields():
    first, second = csrf.issue_csrf_token(), csrf.issue_csrf_token()
    assert first != second
    value = first.get_secret_value()
    assert re.fullmatch(r"[A-Za-z0-9_-]{43}", value)
    request = _request(
        [
            ("origin", SITE),
            ("cookie", "other=a; refresh_token=" + value),
            ("cookie", "csrf_token=" + second.get_secret_value()),
            ("x-csrf-token", second.get_secret_value()),
        ]
    )
    checks = csrf._check(request, _settings())
    assert checks.refresh_cookie == first and checks.origin_valid and checks.csrf_valid
    assert value not in repr(checks) and second.get_secret_value() not in repr(checks)


@pytest.mark.parametrize(
    "case",
    [
        "missing_origin",
        "missing_header",
        "missing_cookie",
        "empty",
        "short",
        "non_ascii",
        "mismatch",
        "double_header",
        "double_cookie",
        "double_refresh",
        "empty_allowlist",
        "wrong_origin",
        "bare_refresh",
    ],
)
async def test_refresh_denial_never_enters_rotation(case, monkeypatch):
    private = secrets.token_urlsafe(32)
    value = {"empty": "", "short": "short", "non_ascii": "é" * 43}.get(case, private)
    config = _settings("" if case == "empty_allowlist" else SITE)
    headers = []
    if case != "missing_origin":
        headers.append(("origin", "https://other.example" if case == "wrong_origin" else SITE))
    if case != "missing_header":
        headers.extend(
            [("x-csrf-token", secrets.token_urlsafe(32) if case == "mismatch" else value)]
            * (2 if case == "double_header" else 1)
        )
    if case != "missing_cookie":
        headers.extend([("cookie", "csrf_token=" + value)] * (2 if case == "double_cookie" else 1))
    raw = "refresh_token" if case == "bare_refresh" else "refresh_token=" + private
    headers.extend([("cookie", raw)] * (2 if case == "double_refresh" else 1))
    rotate = AsyncMock()
    monkeypatch.setattr(refresh, "rotate", rotate)
    with pytest.raises(csrf.CsrfError, match="^CSRF_TOKEN_INVALID$") as caught:
        await _refresh(headers, config)
    rotate.assert_not_awaited()
    assert private not in "".join(traceback.format_exception(caught.value))


async def _refresh(headers, config):
    return await csrf.refresh_request(
        _request(headers),
        config,
        async_sessionmaker(),
        secret=SecretBytes(secrets.token_bytes(32)),
        peer_ip=ip_address("127.0.0.1"),
        user_agent=None,
    )


async def test_source_and_double_submit_before_missing_refresh():
    config = _settings()
    with pytest.raises(csrf.CsrfError, match="^CSRF_TOKEN_INVALID$"):
        await _refresh([], config)
    value = csrf.issue_csrf_token().get_secret_value()
    headers = [
        ("referer", SITE + "/ui"),
        ("cookie", "csrf_token=" + value),
        ("x-csrf-token", value),
    ]
    assert await _refresh(headers, config) is refresh.Rejected.INVALID
    assert (
        await _refresh(headers + [("cookie", "refresh_token=")], config) is refresh.Rejected.INVALID
    )


def test_comma_joined_cookie_cannot_fall_back_to_bearer():
    # 代理错误地用逗号合并两个 Cookie 字段，不能把第二个凭证当作不存在。
    value = secrets.token_urlsafe(32)
    request = _request(
        [
            ("origin", SITE),
            ("cookie", "other=a, refresh_token=" + value + "; csrf_token=" + value),
            ("x-csrf-token", value),
        ]
    )
    checks = csrf._check(request, _settings())
    assert checks.refresh_cookie is not None and not checks.csrf_valid
