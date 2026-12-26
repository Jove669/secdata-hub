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
    # 应用启动时会接管根日志和 HTTP 客户端输出。保存 Pytest 的捕获器和传播开关。
    loggers = [
        logging.getLogger(name)
        for name in (None, "httpx", "httpcore", "uvicorn.access", "uvicorn.error", "uvicorn.asgi")
    ]
    loggers.extend(
        log
        for name, log in logging.root.manager.loggerDict.copy().items()
        if name.startswith(("httpx.", "httpcore.")) and isinstance(log, logging.Logger)
    )
    saved = [
        (log, log.level, log.propagate, log.handlers.copy(), log.filters.copy()) for log in loggers
    ]
    try:
        yield
    finally:
        if configured:
            structlog.configure(**original)
        else:
            structlog.reset_defaults()
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(**context)
        for log, level, propagate, handlers, filters in saved:
            log.filters[:] = filters
            for handler in log.handlers.copy():
                log.removeHandler(handler)
                if handler not in handlers:
                    handler.close()
            for handler in handlers:
                log.addHandler(handler)
            log.propagate = propagate
            log.setLevel(level)
