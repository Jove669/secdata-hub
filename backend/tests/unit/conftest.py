"""只为显式使用真实日志配置的单元测试恢复进程状态。"""

import logging

import pytest
import structlog


@pytest.fixture
def restore_logging():
    # 全局配置会影响随后运行的测试。退出时还原进入前的处理器和绑定字段。
    original = structlog.get_config()
    configured = structlog.is_configured()
    context = structlog.contextvars.get_contextvars()
    root = logging.getLogger()
    original_level, handlers = root.level, root.handlers.copy()
    try:
        yield
    finally:
        if configured:
            structlog.configure(**original)
        else:
            structlog.reset_defaults()
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(**context)
        # 没有预装处理器时 basicConfig 会把捕获流挂到根日志器上。
        for handler in root.handlers.copy():
            if handler not in handlers:
                root.removeHandler(handler)
                handler.close()
        root.setLevel(original_level)
