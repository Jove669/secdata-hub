"""首建输入和输出边界。真实事务与已存口令验证另见 TC-AUTH-064。"""

import os
import secrets
import sys

import pytest
from argon2 import extract_parameters
from argon2.low_level import Type
from pydantic import SecretStr

from app.services.bootstrap import _HASHER, BootstrapResult, validate_credentials
from scripts import seed

pytestmark = pytest.mark.unit


def test_independent_salts():
    password = secrets.token_urlsafe(24)
    first, second = _HASHER.hash(password), _HASHER.hash(password)
    assert first != second
    params = extract_parameters(first)
    assert params.type is Type.ID and params.memory_cost == 65536
    assert params.salt_len == 16 and params.time_cost == 3 and params.parallelism == 4
    assert _HASHER.verify(first, password) and _HASHER.verify(second, password)


@pytest.mark.parametrize("length", [15, 128])
def test_exact_limits(length):
    validate_credentials("林" * 64, SecretStr("Aa9" + "z" * (length - 3)))


@pytest.mark.parametrize(
    "user, value",
    [
        ("", "Aa9" * 5),
        ("a b", "Aa9" * 5),
        ("a" * 65, "Aa9" * 5),
        ("lin", "Aa9" * 4 + "zz"),
        ("lin", "Aa9" * 43),
        ("lin", "aZ" * 10),
        ("lin", "Aa9" * 5 + "\x00"),
        ("Aa9" * 5, "Aa9" * 5),
    ],
)
def test_reject_invalid(user, value):
    with pytest.raises(ValueError, match="首建凭证不符合要求"):
        validate_credentials(user, SecretStr(value))


def _pipe(monkeypatch, data):
    read, write = os.pipe()
    with os.fdopen(write, "wb") as stream:
        stream.write(data)
    source = os.fdopen(read, "r", encoding="utf8")
    monkeypatch.setattr(sys, "stdin", source)
    return source


@pytest.mark.parametrize(
    "data",
    [
        b"lin\n",
        b"lin\ninvalid",
        b"lin\n\xff\n",
        b"lin\nvalue\nextra\n",
        b"lin\n" + b"x" * 520 + b"\n",
    ],
)
def test_malformed_pipe(data, monkeypatch):
    with _pipe(monkeypatch, data), pytest.raises(ValueError):
        seed._read_credentials()


def test_no_plain_file(tmp_path, monkeypatch):
    path = tmp_path / "empty"
    path.touch()
    with path.open() as stream:
        monkeypatch.setattr(sys, "stdin", stream)
        with pytest.raises(ValueError, match="管道"):
            seed._read_credentials()


@pytest.mark.parametrize(
    "result,code",
    [
        (BootstrapResult.CREATED, 0),
        (BootstrapResult.UNCHANGED, 0),
        (BootstrapResult.REFUSED, 3),
        (None, 5),
    ],
)
def test_cli_no_echo(monkeypatch, capsys, result, code):
    password = secrets.token_urlsafe(24) + "aZ8! "

    async def run(settings, credentials):
        user, secret = credentials
        assert user == "小林" and secret.get_secret_value() == password
        if result is None:
            raise RuntimeError(password)
        return result

    monkeypatch.setattr(seed, "Settings", lambda **kw: None)
    monkeypatch.setattr(seed, "_run", run)
    with _pipe(monkeypatch, ("小林\r\n" + password + "\r\n").encode()):
        assert seed.main(["--admin"]) == code
    assert seed.main(["--admin", password]) == 2
    out, err = capsys.readouterr()
    assert password not in out + err and "小林" not in out + err
    if result is BootstrapResult.UNCHANGED:
        assert "未验证或更改密码" in out
