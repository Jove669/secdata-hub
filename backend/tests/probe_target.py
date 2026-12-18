"""TC-DB-001：只校验探活配置，不建连，不推断真实权限。"""

import os
import tomllib
from ipaddress import IPv4Address
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote

from pydantic import BaseModel, Field, SecretStr, field_validator
from sqlalchemy import URL

from app.core.config import Settings
from tests.pg_identity import DatabaseIdentity, Identifier

Port = Annotated[int, Field(strict=True, ge=1, le=65535)]


class ProbeTarget(DatabaseIdentity):
    purpose: Literal["application-probe"]
    pg_host: IPv4Address
    pg_port: Port
    app_role: Identifier
    redis_host: IPv4Address
    redis_port: Port
    redis_db: int = Field(strict=True, ge=0)

    @field_validator("pg_host", "redis_host", mode="before")
    @classmethod
    def require_text_address(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("需要 IPv4 地址")
        return value


class ProbeRun(BaseModel, extra="forbid"):
    target: ProbeTarget
    app_password: SecretStr
    redis_password: SecretStr | None = None


class ProbeSettings(Settings):
    target: ProbeTarget = Field(repr=False)
    database_url: str = Field(repr=False)
    redis_url: str = Field(repr=False)

    @classmethod
    def settings_customise_sources(cls, settings_cls, init_settings, **kwargs):
        # 只接受本次显式构造的输入，忽略应用环境变量与文件密钥。
        return (init_settings,)


def load_probe_settings(registry: Path, run: Path) -> ProbeSettings:
    """登记与分配必须独立。只允许结构化字段，避免 URL 查询参数改写目标。"""
    try:
        with registry.open("rb") as stream:
            allowed = ProbeTarget.model_validate(tomllib.load(stream))
        with run.open("rb") as stream:
            allocation = ProbeRun.model_validate(tomllib.load(stream))
    except (OSError, ValueError):
        # TOML 和 Pydantic 的原始异常可能包含输入值。
        raise ValueError("无法读取探活登记或运行清单，请核对文件与必填字段") from None

    if allowed != allocation.target:
        raise ValueError("本次探活目标或应用身份与登记不符")
    if (
        allowed.app_role in {"postgres", "secdata", allowed.database_owner}
        or (allowed.pg_host.is_loopback and allowed.pg_port == 5432)
        or (allowed.redis_host.is_loopback and allowed.redis_port == 6379)
        or allowed.pg_host.is_unspecified
        or allowed.redis_host.is_unspecified
        or (allowed.pg_host, allowed.pg_port) == (allowed.redis_host, allowed.redis_port)
    ):
        raise ValueError("探活目标与默认实例、默认身份冲突或地址不明确")
    if any(key.upper() in {"DATABASE_URL", "REDIS_URL"} for key in os.environ):
        raise ValueError("请在未注入应用连接配置的独立进程运行探活")

    password = allocation.app_password.get_secret_value()
    redis_auth = ""
    if not password.strip():
        raise ValueError("缺少应用测试凭证")
    if allocation.redis_password is not None:
        secret = allocation.redis_password.get_secret_value()
        if not secret.strip():
            raise ValueError("Redis 测试凭证为空")
        redis_auth = f":{quote(secret, safe='')}@"

    url = URL.create(
        "postgresql+asyncpg",
        username=allowed.app_role,
        password=password,
        host=str(allowed.pg_host),
        port=allowed.pg_port,
        database=allowed.database,
    )
    return ProbeSettings(
        _env_file=None,
        target=allowed,
        app_env="test",
        db_echo=False,
        database_url=url.render_as_string(hide_password=False),
        redis_url=f"redis://{redis_auth}{allowed.redis_host}:{allowed.redis_port}/{allowed.redis_db}",
    )
