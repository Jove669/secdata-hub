"""TC-DB-001：全部使用合成输入，禁止发起真实连接。"""

from dataclasses import replace
from pathlib import Path

import pytest
from redis.asyncio.connection import parse_url
from sqlalchemy.engine import make_url

from app.core.config import Settings, get_settings
from tests.probe_target import load_probe_settings

pytestmark = pytest.mark.unit

TARGET = """purpose = "application-probe"
pg_host = "127.0.0.1"
pg_port = 15432
database = "probe_db"
cluster_name = "isolated_run"
database_oid = 16390
database_owner = "probe_manager"
schema_name = "public"
app_role = "probe_reader"
redis_host = "127.0.0.1"
redis_port = 16379
redis_db = 0
"""
RUN = """app_password = "synthetic@:/?#%"
redis_password = "synthetic@:/?#%"
[target]
"""


@pytest.fixture
def files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    for key in ("DATABASE_URL", "REDIS_URL"):
        monkeypatch.delenv(key, raising=False)
    registry = tmp_path / "registry.toml"
    run = tmp_path / "run.toml"
    registry.write_text(TARGET, encoding="utf-8")
    run.write_text(RUN + TARGET, encoding="utf-8")
    return registry, run


def test_fixture_replaces_cached_app_settings(files, pytestconfig, monkeypatch, request):
    registry, run = files
    args = (f"--probe-registry={registry}", f"--probe-run={run}")
    monkeypatch.setenv("SECDATA_INTEGRATION", "1")
    monkeypatch.setattr(pytestconfig.option, "probe_registry", [str(registry)])
    monkeypatch.setattr(pytestconfig.option, "probe_run", [str(run)])
    monkeypatch.setattr(
        pytestconfig, "invocation_params", replace(pytestconfig.invocation_params, args=args)
    )
    previous = get_settings()
    settings = request.getfixturevalue("probe_settings")
    assert settings is not previous
    assert get_settings() is settings
    assert settings.app_env == "test"


@pytest.mark.parametrize("values", [None, ["implicit.toml"], ["a.toml", "b.toml"]])
def test_fixture_rejects_missing_implicit_or_duplicate_target(
    values, pytestconfig, monkeypatch, request
):
    monkeypatch.setenv("SECDATA_INTEGRATION", "1")
    monkeypatch.setattr(pytestconfig.option, "probe_registry", values)
    args = () if not values else tuple(f"--probe-registry={v}" for v in values[1:])
    monkeypatch.setattr(
        pytestconfig, "invocation_params", replace(pytestconfig.invocation_params, args=args)
    )
    with pytest.raises(pytest.fail.Exception, match="--probe-registry"):
        request.getfixturevalue("probe_settings")


def test_explicit_target_ignores_dotenv_and_cache(files, monkeypatch, tmp_path):
    work = tmp_path / "backend"
    work.mkdir()
    monkeypatch.chdir(work)
    # 本例需要真实的两层配置来源，只在切入本例临时目录后打开。
    monkeypatch.setitem(Settings.model_config, "env_file", (".env", "../.env"))
    (tmp_path / ".env").write_text("DATABASE_URL=development", encoding="utf-8")
    (work / ".env").write_text("REDIS_URL=development", encoding="utf-8")
    assert get_settings().database_url == get_settings().redis_url == "development"

    settings = load_probe_settings(*files)
    assert settings.app_env == "test"
    pg = make_url(settings.database_url)
    assert (pg.host, pg.port, pg.database, pg.username) == (
        "127.0.0.1",
        15432,
        "probe_db",
        "probe_reader",
    )
    redis = parse_url(settings.redis_url)
    assert (redis["host"], redis["port"], redis["db"]) == ("127.0.0.1", 16379, 0)
    assert pg.password == redis["password"] == "synthetic@:/?#%"
    assert "synthetic" not in repr(settings)
    assert "synthetic" not in str(settings)


@pytest.mark.parametrize("missing", ["registry", "run"])
def test_missing_file_cannot_use_development_config(files, monkeypatch, missing):
    monkeypatch.setenv("DATABASE_URL", "development")
    monkeypatch.setenv("REDIS_URL", "development")
    registry, run = files
    (registry if missing == "registry" else run).unlink()
    with pytest.raises(ValueError, match="无法读取"):
        load_probe_settings(*files)


@pytest.mark.parametrize("key", ["DATABASE_URL", "REDIS_URL"])
def test_conflicting_process_config_fails(files, monkeypatch, key):
    monkeypatch.setenv(key, "synthetic")
    with pytest.raises(ValueError, match="独立进程"):
        load_probe_settings(*files)


@pytest.mark.parametrize(
    ("original", "replacement"),
    [
        ("127.0.0.1", "127.0.0.2"),
        ("15432", "15433"),
        ("probe_db", "different_db"),
        ("isolated_run", "old_run"),
        ("16390", "16777"),
        ("probe_manager", "another_owner"),
        ("public", "other_schema"),
        ("probe_reader", "migration_role"),
        ("16379", "16380"),
        ("redis_db = 0", "redis_db = 1"),
    ],
)
def test_allocation_must_match_registry(files, original, replacement):
    _, run = files
    run.write_text(RUN + TARGET.replace(original, replacement, 1), encoding="utf-8")
    with pytest.raises(ValueError, match="登记不符"):
        load_probe_settings(*files)


@pytest.mark.parametrize(
    "bad_run",
    [
        RUN.replace("app_password", "migration_password") + TARGET,
        RUN.replace("app_password", "management_password") + TARGET,
        RUN.replace("synthetic@:/?#%", " ", 1) + TARGET,
        RUN + TARGET.replace("application-probe", "migration"),
        RUN + TARGET.replace("app_role", "wrong_role"),
        RUN + TARGET.replace("probe_db", "probe_db?host=other"),
        RUN + TARGET.replace("15432", "65536"),
        RUN + TARGET.replace("redis_db = 0", ""),
        RUN + TARGET.replace("redis_db = 0", "redis_db = false"),
        RUN + TARGET + "redis_db = 3",
        RUN + TARGET + 'database_url = "synthetic"',
    ],
)
def test_reject_invalid_input_without_echoing_secrets(files, bad_run):
    _, run = files
    run.write_text(bad_run, encoding="utf-8")
    with pytest.raises(ValueError) as error:
        load_probe_settings(*files)
    assert "synthetic" not in str(error.value)


@pytest.mark.parametrize(
    ("original", "replacement"),
    [("15432", "5432"), ("16379", "6379"), ("probe_reader", "postgres"), ("16379", "15432")],
)
def test_matching_manifests_cannot_enable_known_unsafe_targets(files, original, replacement):
    registry, run = files
    target = TARGET.replace(original, replacement)
    registry.write_text(target, encoding="utf-8")
    run.write_text(RUN + target, encoding="utf-8")
    with pytest.raises(ValueError, match="冲突"):
        load_probe_settings(*files)
