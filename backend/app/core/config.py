"""应用配置：唯一的环境变量入口。

规则（见 docs/ARCHITECTURE.md §1、AGENTS.md §2）：
- 只读环境变量与 `.env`，不在代码里硬编码连接串或密钥。
- 未在 `Settings` 中声明的变量不会被读取（`extra="ignore"`），避免 P1 变量在 P0 被误用。
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Literal, Self

from pydantic import AliasChoices, Field, HttpUrl, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError

_RESERVED_ROLES = {"postgres", "secdata", "secdata_init"}


class Settings(BaseSettings):
    """全局配置。字段名小写，环境变量名大写（大小写不敏感匹配）。"""

    model_config = SettingsConfigDict(
        # 支持从仓库根目录或 backend/ 目录启动
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        hide_input_in_errors=True,
    )

    # ---- 应用 ----
    app_env: Literal["dev", "test", "prod"] = "dev"
    app_name: str = "SecData Hub"
    log_level: str = "INFO"
    log_format: Literal["console", "json"] = "console"

    # ---- 管理 API ----
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    allowed_origins: str = ""
    cors_allow_origins: str = "http://localhost:5173"

    # ---- 数据库 ----
    database_url: str = Field(default="", repr=False, exclude=True)
    app_db_host: Literal["localhost", "postgres"] = "localhost"
    app_db_name: str = "secdata"
    app_db_user: str = "secdata_app"
    app_db_password: SecretStr | None = Field(default=None, repr=False, exclude=True)
    # 旧版混合配置必须停下重配。绝不把其他身份的凭证当成应用配置。
    unexpected_credential: None = Field(
        default=None,
        exclude=True,
        repr=False,
        validation_alias=AliasChoices(
            "POSTGRES_USER",
            "POSTGRES_PASSWORD",
            "MIGRATION_DATABASE_URL",
            "PGUSER",
            "PGPASSWORD",
            "PGPASSFILE",
        ),
    )
    db_pool_size: int = Field(default=10, ge=1, le=100)
    db_pool_max_overflow: int = Field(default=0, ge=0, le=100)
    db_echo: bool = False

    # ---- Redis ----
    redis_url: str = Field(default="redis://localhost:6379/0", repr=False, exclude=True)

    @property
    def csrf_origins(self) -> frozenset[str]:
        # 旧环境未配置时拒绝所有 Cookie 认证请求，不能借用 CORS 的默认来源。
        return frozenset(item.strip() for item in self.allowed_origins.split(",") if item.strip())

    @model_validator(mode="after")
    def _check_csrf_origins(self) -> Self:
        for origin in self.csrf_origins:
            # 仅接受浏览器序列化后的源。拒绝路径、用户信息、通配符及显式默认端口。
            if (
                not re.fullmatch(r"https?://[a-z0-9.\[\]:-]+", origin)
                or str(HttpUrl(origin)) != origin + "/"
                or (self.app_env == "prod" and not origin.startswith("https://"))
            ):
                raise ValueError("认证来源配置无效")
        return self

    @model_validator(mode="after")
    def _application_database(self) -> Self:
        parts = {"app_db_host", "app_db_name", "app_db_user", "app_db_password"}
        if "database_url" in self.model_fields_set:
            if not self.database_url.strip() or parts & self.model_fields_set:
                raise ValueError("应用数据库配置缺失或来源冲突")
            # 显式 URL 也要按解码后的角色核验。驱动会用查询参数覆盖用户名等选项。
            if "://" in self.database_url:
                try:
                    url = make_url(self.database_url)
                except (ArgumentError, ValueError):
                    raise ValueError("无效的应用数据库地址") from None
                if (
                    url.drivername != "postgresql+asyncpg"
                    or not url.username
                    or len(url.username.encode()) > 63
                    or not url.host
                    or not url.database
                    or url.username.lower() in _RESERVED_ROLES
                    or url.password == "change_me_before_first_run"
                    or url.query
                ):
                    raise ValueError("应用连接必须使用独立身份且不带查询参数")
            return self

        password = self.app_db_password.get_secret_value() if self.app_db_password else None
        if parts & self.model_fields_set:
            if not password or not password.strip() or password == "change_me_before_first_run":
                raise ValueError("请设置独立的应用密码")
            # URL 中的库名可改变目标，开发配置只用普通的小写 PostgreSQL 标识符。
            if (
                not all(
                    re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", name)
                    for name in (self.app_db_name, self.app_db_user)
                )
                or self.app_db_user in _RESERVED_ROLES
            ):
                raise ValueError("请核对应用库名和低权限角色")
        # 传原始密码，让 SQLAlchemy 编码 @、/ 等字符。无配置时不再内置密码。
        url = URL.create(
            "postgresql+asyncpg",
            username=self.app_db_user,
            password=password,
            host=self.app_db_host,
            port=5432,
            database=self.app_db_name,
        )
        self.database_url = url.render_as_string(hide_password=False)
        return self

    @field_validator("log_level")
    @classmethod
    def _upper_log_level(cls, v: str) -> str:
        return v.upper()

    @property
    def cors_origins(self) -> list[str]:
        """把逗号分隔的来源拆成列表，供 CORSMiddleware 使用。"""
        return [item.strip() for item in self.cors_allow_origins.split(",") if item.strip()]

    @property
    def is_prod(self) -> bool:
        return self.app_env == "prod"

    @property
    def alembic_url(self) -> str:
        """仅保留应用 URL 的驱动转换。迁移入口不使用应用身份。"""
        return self.database_url.replace("+asyncpg", "")


@lru_cache
def get_settings() -> Settings:
    """进程内单例。测试中通过 `get_settings.cache_clear()` 重置。"""
    return Settings()
