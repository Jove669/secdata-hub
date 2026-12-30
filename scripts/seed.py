#!/usr/bin/env python
"""P1-02 预置角色和权限。只在受控初始化窗口显式执行。"""

import asyncio
import sys

from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.services.role_seed import SeedBusy, SeedConflict, expected_catalog, seed_roles


async def _run(settings: Settings) -> bool:
    # 仅接受显式进程配置。无密码时禁止驱动回退到本机密码文件。
    url = make_url(settings.database_url)
    if (
        any(key.startswith("app_db_") for key in settings.model_fields_set)
        or url.drivername != "postgresql+asyncpg"
        or not (url.password and url.password.strip())
        or not (url.username and url.host and url.database)
        or url.query
    ):
        raise ValueError("需要独立数据库连接")
    engine = create_async_engine(
        url,
        poolclass=NullPool,
        isolation_level="READ COMMITTED",
        connect_args={"timeout": 5, "command_timeout": 10},
        hide_parameters=True,
        echo=False,
    )
    try:
        return await seed_roles(async_sessionmaker(engine))
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args == ["--dry-run"]:
        catalog = expected_catalog()
        print(
            f"预览，不连接数据库。角色 {len(catalog.roles)}，权限 {len(catalog.permissions)}，"
            f"映射 {len(catalog.grants)}。不创建管理员。"
        )
        return 0
    if args != ["--roles"]:
        print("用法：python scripts/seed.py --dry-run 或 --roles", file=sys.stderr)
        return 0 if args in (["--help"], ["-h"]) else 2
    try:
        created = asyncio.run(_run(Settings(_env_file=None)))
    except SeedConflict:
        print("预置授权不一致，已停止。请核查三表，禁止自动补齐。", file=sys.stderr)
        return 3
    except SeedBusy:
        print("已有初始化事务，请稍后重试。", file=sys.stderr)
        return 4
    except KeyboardInterrupt:
        return 130
    except Exception:
        # 连接错误、配置异常和 SQL 异常可能含凭证。提交确认丢失时须重新核对。
        print("初始化未确认，请核对配置、目标库和权限后重试。", file=sys.stderr)
        return 5
    print("预置授权已提交。" if created else "预置授权完全一致，未写入。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
