"""06-C 开发凭证交付。临时配置、受控命令，不启动实际容器或连接数据库。"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy.engine import make_url

from app.core.config import Settings

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[3]
APP = {"APP_DB_USER": "reader", "APP_DB_PASSWORD": "sample/app@:%", "APP_DB_NAME": "example"}
INIT = {"POSTGRES_USER": "owner", "POSTGRES_PASSWORD": "sample/init"}
MIGRATION = "postgresql+asyncpg://migrator:sample-migration@localhost:1/example"


def _env():
    env = {
        k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATH") if k in os.environ
    }
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env["PATH"]
    env["PYTHONUTF8"] = "1"
    return env


def _bash():
    if sys.platform == "win32":
        # Windows 系统同名命令可能指向 WSL，本组用 Git Bash 运行临时工作区。
        root = Path(shutil.which("git")).resolve().parents[1]
        if root.name.lower() in {"mingw64", "mingw32", "ucrt64"}:
            root = root.parent
        return root / "bin" / "bash.exe"
    return "bash"


def _write(path, fields):
    path.write_text("".join(f"{key}={value}\n" for key, value in fields.items()), encoding="utf8")


@pytest.mark.parametrize("host", ["localhost", "postgres"])
def test_application_url_and_secret_fields(tmp_path, host):
    _write(tmp_path / ".env", {**APP, "APP_DB_HOST": host})
    _write(tmp_path / ".env.postgres", INIT)
    settings = Settings(_env_file=tmp_path / ".env")
    url = make_url(settings.database_url)
    assert (url.host, url.port, url.username, url.password, url.database) == (
        host,
        5432,
        "reader",
        APP["APP_DB_PASSWORD"],
        "example",
    )
    assert "sample" not in repr(settings) + settings.model_dump_json()


@pytest.mark.parametrize(
    "values",
    [
        {**APP, **INIT},
        {**APP, "MIGRATION_DATABASE_URL": MIGRATION},
        {**APP, "DATABASE_URL": MIGRATION},
        {**APP, "APP_DB_USER": "secdata_init"},
        {**APP, "APP_DB_PASSWORD": ""},
        {**APP, "APP_DB_NAME": "example?user=owner"},
        {"DATABASE_URL": "postgresql+asyncpg://%70ostgres:sample@localhost/db"},
        {"DATABASE_URL": "postgresql+asyncpg://reader:sample@localhost/db?user=owner"},
        {"DATABASE_URL": "postgresql+asyncpg://localhost/db"},
        {**APP, "PGPASSWORD": "sample/init"},
        {"DATABASE_URL": "postgresql+asyncpg://" + "x" * 64 + ":sample@localhost/db"},
    ],
)
def test_app_rejects_mixed_or_unsafe_credentials(tmp_path, values):
    _write(tmp_path / ".env", values)
    with pytest.raises(ValueError) as caught:
        Settings(_env_file=tmp_path / ".env")
    assert "sample" not in str(caught.value)


def _services():
    return {
        "postgres": {"environment": {**INIT, "POSTGRES_DB": "example", "TZ": "UTC"}},
        "redis": {},
        "backend": {
            "environment": {
                **APP,
                "APP_DB_HOST": "postgres",
                "APP_ENV": "dev",
                "APP_NAME": "SecData Hub",
                "DB_POOL_SIZE": "10",
                "DB_POOL_MAX_OVERFLOW": "0",
                "DB_ECHO": "false",
                "LOG_LEVEL": "INFO",
                "LOG_FORMAT": "console",
                "CORS_ALLOW_ORIGINS": "http://localhost:5173",
                "REDIS_URL": "redis://redis:6379/0",
            }
        },
    }


@pytest.mark.parametrize(
    "case",
    [
        "valid",
        "missing",
        "missing_init",
        "missing_user",
        "app_override",
        "pg_override",
        "log_override",
        "missing_password",
        "wrong_host",
        "legacy_file",
        "empty",
        "placeholder",
        "override",
        "same_role",
        "same_secret",
        "truncated",
        "mismatch",
        "unexpected",
        "leaked",
        "config_error",
        "invalid_json",
    ],
)
def test_dev_script_checks_before_start(tmp_path, case):
    (tmp_path / "scripts").mkdir()
    for script in ("dev.sh", "check_dev_config.py"):
        shutil.copyfile(ROOT / "scripts" / script, tmp_path / "scripts" / script)
    env = _env()
    services = _services()
    backend = services["backend"]["environment"]
    postgres = services["postgres"]["environment"]
    app, init = APP.copy(), INIT.copy()
    if case == "missing_user":
        del app["APP_DB_USER"]
    if case == "app_override":
        env["APP_DB_USER"] = "other"
    if case == "pg_override":
        env["PGPASSWORD"] = "sample-inherited"
    if case == "log_override":
        app["LOG_LEVEL"] = "INFO"
        env["LOG_LEVEL"] = backend["LOG_LEVEL"] = "DEBUG"
    if case == "missing_password":
        del app["APP_DB_PASSWORD"]
    if case == "wrong_host":
        app["APP_DB_HOST"] = "postgres"
    if case == "legacy_file":
        app.update(INIT)
    if case == "empty":
        backend["APP_DB_PASSWORD"] = app["APP_DB_PASSWORD"] = ""
    if case == "placeholder":
        init["POSTGRES_PASSWORD"] = postgres["POSTGRES_PASSWORD"] = "change_me_before_first_run"
    if case == "override":
        env["POSTGRES_USER"] = "sample-override"
    if case == "same_role":
        init["POSTGRES_USER"] = postgres["POSTGRES_USER"] = app["APP_DB_USER"]
    if case == "same_secret":
        init["POSTGRES_PASSWORD"] = postgres["POSTGRES_PASSWORD"] = app["APP_DB_PASSWORD"]
    if case == "truncated":
        init["POSTGRES_USER"] = postgres["POSTGRES_USER"] = "r" * 64
        app["APP_DB_USER"] = backend["APP_DB_USER"] = "r" * 63
    if case == "mismatch":
        backend["APP_DB_USER"] = "other"
    if case == "unexpected":
        backend["UNEXPECTED"] = "sample-extra"
    if case == "leaked":
        backend["APP_NAME"] = "prefix-" + init["POSTGRES_PASSWORD"]
    if case != "missing":
        _write(tmp_path / ".env", app)
    if case != "missing_init":
        _write(tmp_path / ".env.postgres", init)
    before = {p.name: p.read_bytes() for p in tmp_path.glob(".env*")}
    payload = "sample-invalid" if case == "invalid_json" else json.dumps({"services": services})
    (tmp_path / "config.json").write_text(payload, encoding="utf8")
    env["FAKE_RESULT"] = "1" if case == "config_error" else "0"
    # 函数只存在于当前 Bash。合法配置也在模拟 up 时停止，不把状态查询算作通过。
    command = """
docker() {
    [[ "$1 $2 $3 $4 $5" == "compose --env-file .env --env-file .env.postgres" ]] || exit 99
    [[ "$6 $7" == "-f deploy/docker-compose.yml" ]] || exit 99
    echo "$8" >> calls
    echo "sample-stderr" >&2
    if [[ "$8" == config ]]; then
        cat config.json
        return "$FAKE_RESULT"
    fi
    return 1
}
source scripts/dev.sh
"""
    result = subprocess.run(
        [_bash(), "-c", command, "scripts/dev.sh"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        encoding="utf8",
        timeout=15,
    )
    assert "sample" not in result.stdout + result.stderr
    assert result.returncode == (5 if case == "valid" else 4), result.stderr
    calls = tmp_path / "calls"
    assert before == {p.name: p.read_bytes() for p in tmp_path.glob(".env*")}
    if case in {"missing", "missing_init"}:
        assert not calls.exists()
    else:
        assert calls.read_text().splitlines() == (
            ["config", "up"] if case == "valid" else ["config"]
        )


@pytest.mark.parametrize("role", ["none", "app", "init", "migration", "malformed"])
def test_alembic_only_accepts_explicit_migration_env(tmp_path, role):
    # 截在实际创建引擎之前，验证传给 SQLAlchemy 的身份。绝不发起连接。
    _write(tmp_path / ".env", {"DATABASE_URL": MIGRATION, "MIGRATION_DATABASE_URL": MIGRATION})
    env = _env()
    env["DATABASE_URL"] = "postgresql+asyncpg://reader:sample@localhost:1/example"
    if role != "none":
        user = {
            "app": "secdata_app",
            "init": "secdata_init",
            "migration": "migrator",
            "malformed": "bad",
        }[role]
        env["MIGRATION_DATABASE_URL"] = (
            "sample-invalid" if role == "malformed" else MIGRATION.replace("migrator", user)
        )
    code = """
import runpy, sys
from alembic import context
from alembic.config import Config
import sqlalchemy.ext.asyncio as sa
context.config=Config()
context.is_offline_mode=lambda: False
def inspect_target(config, **kwargs):
    url=config["sqlalchemy.url"]
    if url.username=="migrator" and url.password=="sample-migration" and url.database=="example":
        raise SystemExit(23)
    raise SystemExit(24)
sa.async_engine_from_config=inspect_target
runpy.run_path(sys.argv[1])
"""
    result = subprocess.run(
        [sys.executable, "-I", "-c", code, str(ROOT / "backend/migrations/env.py")],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        encoding="utf8",
        timeout=15,
    )
    assert result.returncode == (23 if role == "migration" else 1)
    assert not result.stdout
    assert result.stderr == ("" if role == "migration" else "[migrate] online_migration_failed\n")


async def test_unconfigured_engine_never_uses_driver_defaults(monkeypatch):
    from app.core.db import dispose_engine, init_engine

    engine = init_engine(Settings(_env_file=None))

    def unexpected_driver(*args, **kwargs):
        pytest.fail("没有应用密码，不应调用数据库驱动")

    monkeypatch.setattr(engine.sync_engine.dialect, "connect", unexpected_driver)
    try:
        with pytest.raises(RuntimeError, match="缺少应用数据库密码"):
            async with engine.connect():
                pytest.fail("不应建连")
    finally:
        await dispose_engine()


def test_migration_wrapper_removes_other_identities(tmp_path):
    (tmp_path / "scripts").mkdir()
    shutil.copyfile(ROOT / "scripts/migrate.sh", tmp_path / "scripts/migrate.sh")
    env = {
        **_env(),
        **APP,
        **INIT,
        "MIGRATION_DATABASE_URL": MIGRATION,
        "DATABASE_URL": "sample/app",
    }
    stub = tmp_path / "alembic"
    stub.write_text(
        """#!/usr/bin/env bash
    [[ -n "$MIGRATION_DATABASE_URL" && "$*" == "current" ]] || exit 99
    [[ -z "${APP_DB_PASSWORD-}${POSTGRES_PASSWORD-}${DATABASE_URL-}" ]] || exit 98
    exit 23
""",
        encoding="utf8",
        newline="\n",
    )
    stub.chmod(0o700)
    command = 'export PATH="$PWD:$PATH"; exec bash scripts/migrate.sh current'
    result = subprocess.run(
        [_bash(), "-c", command], cwd=tmp_path, env=env, capture_output=True, timeout=15
    )
    assert result.returncode == 23 and not result.stdout and not result.stderr


def test_compose_and_image_inputs_are_explicit():
    # 静态检查只能证明声明范围，实际发送的构建上下文和各镜像层留给 TC-DEV-012。
    deploy = ROOT / "deploy"
    compose = (deploy / "docker-compose.yml").read_text(encoding="utf8")
    backend = compose.split("\n  backend:\n", 1)[1].split("\nvolumes:", 1)[0]
    assert "env_file:" not in backend and "POSTGRES_" not in backend
    assert "MIGRATION_DATABASE_URL" not in compose
    for key in APP:
        assert f"{key}: ${{{key}:?" in backend
    assert "APP_DB_HOST: postgres" in backend
    assert not (deploy / "Dockerfile.backend.dockerignore").exists()
    rules = (ROOT / ".dockerignore").read_text(encoding="utf8").splitlines()
    assert "**" in rules and rules[-1] == "**/.env*"
    dockerfile = (deploy / "Dockerfile.backend").read_text(encoding="utf8")
    assert dockerfile.index("COPY pyproject.toml README.md LICENSE") < dockerfile.index("RUN pip")
    for name in ("backend/app", "collector", "processor", "dispatcher"):
        assert f"!{name}/**/*.py" in rules
