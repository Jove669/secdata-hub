#!/usr/bin/env python
"""P1-02 预置角色和权限。只在受控初始化窗口显式执行。"""

import asyncio
import os
import stat
import sys

from pydantic import SecretStr
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.services.bootstrap import BootstrapResult, bootstrap_admin
from app.services.role_seed import SeedBusy, SeedConflict, expected_catalog, seed_roles


def _read_credentials() -> tuple[str, SecretStr]:
    # 只收受控管道。拒绝终端回显和普通文件重定向，按字节限长，避免静默截断。
    stream = sys.stdin.buffer
    if not stat.S_ISFIFO(os.fstat(stream.fileno()).st_mode):
        raise ValueError("需要受控输入管道")
    lines = []
    for limit in (64, 128):
        raw = stream.readline(limit * 4 + 3)
        if not raw.endswith(b"\n"):
            raise ValueError("输入不完整")
        lines.append(raw[:-1].removesuffix(b"\r").decode("utf-8"))
    if stream.read(1):
        raise ValueError("输入行数不符")
    return lines[0], SecretStr(lines[1])


async def _run(
    settings: Settings, credentials: tuple[str, SecretStr] | None = None
) -> bool | BootstrapResult:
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
        factory = async_sessionmaker(engine)
        if credentials is not None:
            return await bootstrap_admin(factory, *credentials)
        return await seed_roles(factory)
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
    if args not in (["--roles"], ["--admin"]):
        print("用法：python scripts/seed.py --dry-run、--roles 或 --admin", file=sys.stderr)
        return 0 if args in (["--help"], ["-h"]) else 2
    try:
        settings = Settings(_env_file=None)
        if args == ["--admin"]:
            result = asyncio.run(_run(settings, _read_credentials()))
            if result is BootstrapResult.REFUSED:
                print("首建条件不符，请核查权限清单与已有账户，禁止覆盖。", file=sys.stderr)
                return 3
            if result is BootstrapResult.UNCHANGED:
                print("已有初始管理员，未验证或更改密码。")
                return 0
            if result is not BootstrapResult.CREATED:
                return 5
            print("首个管理员已创建，已设置首次改密标记。")
            return 0
        created = asyncio.run(_run(settings))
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
        print("初始化未确认，请核查输入、目标库、权限和审计后再处理。", file=sys.stderr)
        return 5
    print("预置授权已提交。" if created else "预置授权完全一致，未写入。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
