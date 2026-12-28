"""Alembic 迁移环境（异步引擎）。

- 在线迁移只读进程环境 MIGRATION_DATABASE_URL，离线生成 SQL 不需要凭证。
- 元数据来自 `app.models.Base`；P1 起各模型 import 到 `app/models/__init__.py`。
- 迁移必须能在空库上 `upgrade head` 与 `downgrade base` 各跑通一次
  （docs/DATA_MODEL.md §13）。
"""

import asyncio
from logging.config import fileConfig

from alembic import context
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import pool
from sqlalchemy.engine import URL, Connection, make_url
from sqlalchemy.ext.asyncio import async_engine_from_config

from app.models import Base, register_models

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

register_models()
target_metadata = Base.metadata


class MigrationSettings(BaseSettings):
    # Alembic 动态载入本文件，须立即解析 SecretStr，延迟注解会让在线配置无法实例化。
    # 与应用配置隔离，不能从当前目录或上级目录的 .env 自动补齐。
    model_config = SettingsConfigDict(env_file=None, hide_input_in_errors=True)
    migration_database_url: SecretStr


def _database_url() -> URL:
    url = make_url(MigrationSettings().migration_database_url.get_secret_value())
    # 这里只做建连前的输入检查。目标归属与实际授权还需在独立环境复核。
    if (
        url.drivername != "postgresql+asyncpg"
        or not url.host
        or not url.database
        or not url.username
        or len(url.username.encode()) > 63
        or not url.password
        or not url.password.strip()
        or url.password == "change_me_before_first_run"
        or url.username.lower() in {"secdata_app", "secdata_init", "secdata", "postgres"}
        or url.query
    ):
        raise ValueError("请核对迁移目标与专用角色")
    return url


def run_migrations_offline() -> None:
    """离线模式：只生成 SQL，不连库（`alembic upgrade head --sql`）。"""
    context.configure(
        dialect_name="postgresql",
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def _do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        compare_server_default=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    configuration = config.get_section(config.config_ini_section) or {}
    configuration["sqlalchemy.url"] = _database_url()

    connectable = async_engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    try:
        async with connectable.connect() as connection:
            # 模式 C 在即将执行 DDL 的同一连接上核对登记，失败时禁止进入迁移。
            verify = config.attributes.get("verify_connection")
            if verify is not None:
                raw = await connection.get_raw_connection()
                await verify(raw.driver_connection)
            await connection.run_sync(_do_run_migrations)
    finally:
        await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    try:
        asyncio.run(run_migrations_online())
    except Exception:
        # 驱动异常可能带有连接信息，不向终端转发异常链。
        raise SystemExit("[migrate] online_migration_failed") from None
