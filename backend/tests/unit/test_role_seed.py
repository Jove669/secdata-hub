"""TC-AUTH-033 离线检查，真实提交见 test_pg_role_seed.py。"""

import tomllib
from pathlib import Path

import pytest

from app.services.role_seed import SeedBusy, SeedConflict, expected_catalog
from scripts import seed
from tests.role_matrix import documented_matrix

pytestmark = pytest.mark.unit


def test_matrix():
    roles, cells = documented_matrix()
    catalog = expected_catalog()
    assert catalog.roles == roles
    assert catalog.grants == {key for key, allowed in cells.items() if allowed}
    assert {p[0] for p in catalog.permissions} == {code for _, code in cells}
    for role, *_ in roles:
        assert (role, "event:future") not in catalog.grants
    assert ("operations_engineer", "event:read") in catalog.grants
    assert ("operations_engineer", "event:read:all") not in catalog.grants


def test_installed_seed_packages():
    path = Path(__file__).resolve().parents[3] / "pyproject.toml"
    packages = tomllib.loads(path.read_text("utf8"))["tool"]["setuptools"]["packages"]
    assert {"app.repositories", "app.services"} <= set(packages)


def test_cli_offline(monkeypatch, capsys):
    monkeypatch.setattr(seed, "Settings", lambda **kw: pytest.fail("offline"))
    assert seed.main([]) == 2
    assert seed.main(["--roles", "private-value"]) == 2
    assert seed.main(["--dry-run", "--roles"]) == 2
    assert seed.main(["--dry-run"]) == 0
    out, err = capsys.readouterr()
    assert "预览" in out and "80" in out and "private-value" not in err


@pytest.mark.parametrize("source", ["none", "no_password", "parts", "invalid"])
def test_cli_requires_explicit_url(monkeypatch, capsys, source):
    for key in ("DATABASE_URL", "APP_DB_USER", "APP_DB_PASSWORD", "APP_DB_HOST", "APP_DB_NAME"):
        monkeypatch.delenv(key, raising=False)
    if source == "parts":
        monkeypatch.setenv("APP_DB_PASSWORD", "private-value")
    elif source == "no_password":
        monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://example@localhost/example")
    elif source == "invalid":
        monkeypatch.setenv("DATABASE_URL", "private-value")
    monkeypatch.setattr(seed, "create_async_engine", lambda *a, **kw: pytest.fail("connection"))
    assert seed.main(["--roles"]) == 5
    out, err = capsys.readouterr()
    assert not out and "private-value" not in err


@pytest.mark.parametrize("failure, code", [(SeedConflict, 3), (SeedBusy, 4), (RuntimeError, 5)])
def test_cli_fixed_error(monkeypatch, capsys, failure, code):
    async def fail(settings):
        raise failure("private-value")

    monkeypatch.setattr(seed, "_run", fail)
    monkeypatch.setattr(seed, "Settings", lambda **kwargs: None)
    assert seed.main(["--roles"]) == code
    out, err = capsys.readouterr()
    assert not out and err and "private-value" not in err
