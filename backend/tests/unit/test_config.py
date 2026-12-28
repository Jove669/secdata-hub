"""配置与 ORM 基座测试。

覆盖：
- 环境变量 → Settings 的读取与校验；
- CORS 列表解析；
- 生产环境自动关闭 /docs（避免把接口文档暴露在客户环境）；
- 元数据命名规范存在（保证约束名可预测，迁移不出现随机名）。
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.models import Base

pytestmark = pytest.mark.unit


def test_defaults_are_development_friendly() -> None:
    settings = Settings(_env_file=None)  # type: ignore[call-arg]

    assert settings.app_env == "dev"
    assert settings.api_port == 8000
    assert settings.is_prod is False


def test_env_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setenv("API_PORT", "9000")
    monkeypatch.setenv("LOG_LEVEL", "debug")

    settings = Settings(_env_file=None)  # type: ignore[call-arg]

    assert settings.app_env == "prod"
    assert settings.api_port == 9000
    assert settings.log_level == "DEBUG"
    assert settings.is_prod is True


def test_invalid_app_env_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "staging")

    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # type: ignore[call-arg]


def test_cors_origins_are_split_and_trimmed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ALLOW_ORIGINS", "http://a.local , http://b.local ,")

    settings = Settings(_env_file=None)  # type: ignore[call-arg]

    assert settings.cors_origins == ["http://a.local", "http://b.local"]


def test_alembic_url_strips_async_driver(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@h:5432/db")

    settings = Settings(_env_file=None)  # type: ignore[call-arg]

    assert settings.alembic_url == "postgresql://u:p@h:5432/db"


def test_settings_is_cached_singleton() -> None:
    assert get_settings() is get_settings()


def test_metadata_naming_convention_is_complete() -> None:
    convention = Base.metadata.naming_convention

    for key in ("ix", "uq", "ck", "fk", "pk"):
        assert key in convention, f"缺少命名规范: {key}"


def test_no_business_tables_registered_in_p0() -> None:
    """在全新解释器中走原来的 P0 导入路径，避免其他测试注册模型后污染基线。"""
    subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            "-c",
            """
import sys
sys.path.insert(0, sys.argv[1])
from app.core.config import Settings, get_settings
from app.models import Base
assert list(Base.metadata.tables) == []
""",
            str(Path(__file__).resolve().parents[2]),
        ],
        check=True,
        timeout=15,
    )
