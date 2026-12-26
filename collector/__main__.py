"""Collector 进程入口（P0 骨架）。

运行：`python -m collector --once`

P0 只做三件事：读配置、配日志、打印启动信息后退出。
**不监听端口、不连数据库、不写任何数据**——真实接入逻辑在 P3 实现。
"""

from __future__ import annotations

import argparse
import sys

from app.core.logging import configure_logging, get_logger
from app.core.startup import ServiceParser, startup_settings


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = ServiceParser(prog="collector", description="SecData Hub 日志接入进程")
    parser.add_argument(
        "--once",
        action="store_true",
        help="启动后立即退出（P0 用于冒烟验证进程能否被拉起）",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    with startup_settings("collector") as settings:
        configure_logging(settings.log_level, settings.log_format, service="collector")
    log = get_logger("collector")

    log.info(
        "collector_started",
        env=settings.app_env,
        stage="P0-skeleton",
        note="接收能力（Syslog UDP/TCP、HTTP framing）在 P3 实现",
    )

    if not args.once:
        log.warning("collector_not_implemented", hint="P0 无监听循环，使用 --once 冒烟")
        return 0

    log.info("collector_exited", reason="--once")
    return 0


if __name__ == "__main__":
    sys.exit(main())
