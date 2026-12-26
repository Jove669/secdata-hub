"""仅用于进程入口。日志配置完成前，不让解释器打印原始输入。"""

import argparse
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Literal, NoReturn

from app.core.config import Settings, get_settings


@contextmanager
def startup_settings(
    service: Literal["backend", "collector", "processor", "dispatcher"],
) -> Iterator[Settings]:
    try:
        settings = get_settings()
        # 只在应用入口预检日志级别，不影响复用 Settings 的迁移工具。
        if settings.log_level not in logging.getLevelNamesMapping():
            raise ValueError("unknown logging level")
        yield settings
    except Exception:
        # 配置异常可能包含连接串。只使用入口写死的服务名，保留非零退出状态。
        raise SystemExit(f"{service}: startup_failed") from None


class ServiceParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        # argparse 的默认错误会复述未知参数。prog 由各入口指定，不能取自 argv。
        self.exit(2, f"{self.prog}: invalid_arguments\n")
