"""检查开发栈实际接收的配置。标准输入只接 Compose JSON，禁止回显。"""

import json
import os
import sys
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.config import Settings


class InitSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env.postgres", hide_input_in_errors=True)
    postgres_user: str = Field(pattern=r"^[a-z_][a-z0-9_]{0,62}$")
    postgres_password: SecretStr


class FileSettings(Settings):
    @classmethod
    def settings_customise_sources(cls, settings_cls, dotenv_settings, **kwargs):
        # 对照值必须来自文件。若两边都取宿主覆盖值，配置冲突会被误判成一致。
        return (dotenv_settings,)


def check_delivery(services: dict) -> None:
    # Compose 的宿主环境优先于文件，拒绝从当前终端悄悄补齐或替换数据库身份。
    if any(
        key.upper().startswith(("POSTGRES_", "APP_DB_"))
        or key.upper()
        in {"DATABASE_URL", "MIGRATION_DATABASE_URL", "PGUSER", "PGPASSWORD", "PGPASSFILE"}
        for key in os.environ
    ):
        raise ValueError
    init = InitSettings()
    app = FileSettings(_env_file=Path(".env"))
    if app.app_db_host != "localhost" or app.db_echo:
        raise ValueError
    if not {"app_db_user", "app_db_password", "app_db_name"} <= app.model_fields_set:
        raise ValueError
    password = init.postgres_password.get_secret_value()
    if (
        not init.postgres_user.strip()
        or init.postgres_user == app.app_db_user
        or not password.strip()
        or password == "change_me_before_first_run"
        or init.postgres_password == app.app_db_password
    ):
        raise ValueError

    # 比较最终交付给各服务的值，不能只看模板中变量名不同。
    postgres = services["postgres"]["environment"]
    backend = services["backend"]["environment"]
    if postgres != {
        "POSTGRES_USER": init.postgres_user,
        "POSTGRES_PASSWORD": password,
        "POSTGRES_DB": app.app_db_name,
        "TZ": "UTC",
    }:
        raise ValueError
    if set(services) != {"postgres", "redis", "backend"} or services["redis"].get("environment"):
        raise ValueError
    if backend != {
        "APP_DB_USER": app.app_db_user,
        "APP_DB_PASSWORD": app.app_db_password.get_secret_value(),
        "APP_DB_NAME": app.app_db_name,
        "APP_DB_HOST": "postgres",
        "DB_POOL_SIZE": str(app.db_pool_size),
        "DB_POOL_MAX_OVERFLOW": str(app.db_pool_max_overflow),
        "DB_ECHO": "false",
        "REDIS_URL": "redis://redis:6379/0",
        "APP_ENV": app.app_env,
        "APP_NAME": app.app_name,
        "LOG_LEVEL": app.log_level,
        "LOG_FORMAT": app.log_format,
        "ALLOWED_ORIGINS": app.allowed_origins,
        "CORS_ALLOW_ORIGINS": app.cors_allow_origins,
    } or any(password in value for value in backend.values()):
        raise ValueError


if __name__ == "__main__":
    try:
        check_delivery(json.load(sys.stdin)["services"])
    except Exception:
        # JSON、校验异常和 Compose 原始输出都可能包含密码。
        raise SystemExit(4) from None
