"""Processor 进程入口（P0 骨架）。

运行：`python -m processor --once`

P0 只验证进程可拉起与配置可读；消费循环、解析器、隔离、幂等在 P4/P5 实现。
"""

from __future__ import annotations

import argparse
import sys

from app.core.logging import configure_logging, get_logger
from app.core.startup import ServiceParser, startup_settings


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = ServiceParser(prog="processor", description="SecData Hub 解析标准化进程")
    parser.add_argument("--once", action="store_true", help="启动后立即退出（P0 冒烟）")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    with startup_settings("processor") as settings:
        configure_logging(settings.log_level, settings.log_format, service="processor")
    log = get_logger("processor")

    log.info(
        "processor_started",
        env=settings.app_env,
        stage="P0-skeleton",
        note="解析器（JSON/KV/Syslog）与 Streams 消费在 P4/P5 实现",
    )

    if not args.once:
        log.warning("processor_not_implemented", hint="P0 无消费循环，使用 --once 冒烟")
        return 0

    log.info("processor_exited", reason="--once")
    return 0


if __name__ == "__main__":
    sys.exit(main())
