"""应用配置：唯一的环境变量入口。

规则（见 docs/ARCHITECTURE.md §1、AGENTS.md §2）：
- 只读环境变量与 `.env`，不在代码里硬编码连接串或密钥。
- 未在 `Settings` 中声明的变量不会被读取（`extra="ignore"`），避免 P1 变量在 P0 被误用。
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """全局配置。字段名小写，环境变量名大写（大小写不敏感匹配）。"""

    model_config = SettingsConfigDict(
        # 支持从仓库根目录或 backend/ 目录启动
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ---- 应用 ----
    app_env: Literal["dev", "test", "prod"] = "dev"
    app_name: str = "SecData Hub"
    log_level: str = "INFO"
    log_format: Literal["console", "json"] = "console"

    # ---- 管理 API ----
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    cors_allow_origins: str = "http://localhost:5173"

    # ---- 数据库 ----
    database_url: str = "postgresql+asyncpg://secdata:secdata@localhost:5432/secdata"
    db_pool_size: int = Field(default=10, ge=1, le=100)
    db_pool_max_overflow: int = Field(default=0, ge=0, le=100)
    db_echo: bool = False

    # ---- Redis ----
    redis_url: str = "redis://localhost:6379/0"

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
        """Alembic 使用同步 URL；这里只做驱动替换，供 env.py 调用。"""
        return self.database_url.replace("+asyncpg", "")


@lru_cache
def get_settings() -> Settings:
    """进程内单例。测试中通过 `get_settings.cache_clear()` 重置。"""
    return Settings()
