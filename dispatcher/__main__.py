"""Dispatcher 进程入口（P0 骨架）。

运行：`python -m dispatcher --once`

P0 只验证进程可拉起；输出适配器、退避、死信在 P6 实现（Syslog 格式待 OPEN-005 定稿）。
"""

from __future__ import annotations

import argparse
import sys

from app.core.logging import configure_logging, get_logger
from app.core.startup import ServiceParser, startup_settings


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = ServiceParser(prog="dispatcher", description="SecData Hub 下游转发进程")
    parser.add_argument("--once", action="store_true", help="启动后立即退出（P0 冒烟）")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    with startup_settings("dispatcher") as settings:
        configure_logging(settings.log_level, settings.log_format, service="dispatcher")
    log = get_logger("dispatcher")

    log.info(
        "dispatcher_started",
        env=settings.app_env,
        stage="P0-skeleton",
        note="HTTP/Syslog 输出与重试在 P6 实现（格式待 OPEN-005 定稿）",
    )

    if not args.once:
        log.warning("dispatcher_not_implemented", hint="P0 无投递循环，使用 --once 冒烟")
        return 0

    log.info("dispatcher_exited", reason="--once")
    return 0


if __name__ == "__main__":
    sys.exit(main())
