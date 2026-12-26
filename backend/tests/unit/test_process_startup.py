"""TC-LOG-009：通过真实 Python 入口检查退出状态和两条标准流。"""

import json
import os
import re
import subprocess
import sys
from base64 import b64encode
from datetime import datetime, timedelta
from urllib.parse import quote

import pytest

pytestmark = pytest.mark.unit
WORKERS = ("collector", "processor", "dispatcher")
SERVICES = ("backend", *WORKERS)
# 运行真实 Uvicorn 启停流程。空套接字列表不绑定端口，启动完成后请求正常退出。
BACKEND = """
import asyncio
import uvicorn
from app.core.db import get_engine

async def run():
    server = uvicorn.Server(uvicorn.Config("app.main:app", lifespan="on"))
    async def stop():
        while not server.started:
            await asyncio.sleep(0.01)
        server.should_exit = True
    watcher = asyncio.create_task(stop())
    try:
        await server.serve(sockets=[])
        if not server.started or server.lifespan.shutdown_failed:
            raise SystemExit(3)
    finally:
        watcher.cancel()
        await asyncio.gather(watcher, return_exceptions=True)
        # 即使 Redis 初始化或关闭失败，也不能留下可复用的引擎。
        try:
            get_engine()
        except RuntimeError:
            pass
        else:
            raise AssertionError("engine still registered")
asyncio.run(run())
"""

# 仅在指定子进程内注入关闭异常，保留实际初始化和清理过程。
FAIL_SHUTDOWN = """
from app import main
close = main.dispose_redis

async def fail_close():
    await close()
    raise RuntimeError("sample/bad")

main.dispose_redis = fail_close
"""


def _run(tmp_path, service, *args, backend=BACKEND, **overrides):
    # Settings 同时读取当前目录和父目录的 .env，两层都必须处于本例的临时目录。
    work = tmp_path / "app"
    work.mkdir()
    env = {
        key: os.environ[key]
        for key in ("SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP")
        if key in os.environ
    }
    env.update(
        APP_ENV="test",
        APP_NAME="sample/name",
        API_HOST="sample/host",
        LOG_FORMAT="json",
        DATABASE_URL="postgresql+asyncpg://sample:sample-pg@127.0.0.1:1/sample",
        REDIS_URL="redis://:sample-redis@127.0.0.1:1/0",
    )
    env.update(overrides)
    entry = ("-c", backend) if service == "backend" else ("-m", service, *args)
    result = subprocess.run(
        [sys.executable, "-I", "-X", "utf8", *entry],
        cwd=work,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        timeout=20,
        check=False,
    )
    for marker in ("sample/name", "sample/host", "sample-pg", "sample-redis", "sample/bad"):
        for value in (
            marker,
            marker.replace("/", "\\/"),
            quote(marker, safe=""),
            b64encode(marker.encode()).decode(),
        ):
            assert value not in result.stdout + result.stderr
    assert not re.search(
        r"Traceback|ValidationError|input_value|postgresql://|redis://",
        result.stdout + result.stderr,
    )
    return result


def _event(line, fmt, service, level, operation):
    expected = {"operation": service + "_" + operation, "service": service}
    if fmt == "json":
        record = json.loads(line)
        timestamp = record.pop("timestamp")
        assert record == {"level": level, **expected}
    else:
        timestamp, rest = line.split(maxsplit=1)
        label, fields = rest.split("]", 1)
        assert label.rstrip() == "[" + level
        assert sorted(fields.split()) == sorted(f"{k}={v}" for k, v in expected.items())
    assert datetime.fromisoformat(timestamp).utcoffset() == timedelta(0)


def _server_messages(stderr, *, failed=False, shutdown_failed=False):
    # Uvicorn 自身的启停提示也要核对，不能靠屏蔽 stderr 通过检查。
    lines = stderr.splitlines()
    assert re.fullmatch(r"INFO:\s+Started server process \[\d+\]", lines[0])
    assert re.fullmatch(r"INFO:\s+Waiting for application startup\.", lines[1])
    if failed:
        assert len(lines) == 4
        assert re.fullmatch(r"ERROR:\s+backend: startup_failed", lines[2])
        assert re.fullmatch(r"ERROR:\s+Application startup failed\. Exiting\.", lines[3])
    else:
        assert re.fullmatch(r"INFO:\s+Application startup complete\.", lines[2])
        assert re.fullmatch(r"INFO:\s+Shutting down", lines[3])
        assert re.fullmatch(r"INFO:\s+Waiting for application shutdown\.", lines[4])
        if shutdown_failed:
            assert len(lines) == 8
            assert re.fullmatch(r"ERROR:\s+backend: shutdown_failed", lines[5])
            assert re.fullmatch(r"ERROR:\s+Application shutdown failed\. Exiting\.", lines[6])
        else:
            assert len(lines) == 7
            assert re.fullmatch(r"INFO:\s+Application shutdown complete\.", lines[5])
        assert lines[-1] == lines[0].replace("Started", "Finished")


@pytest.mark.parametrize("service", SERVICES)
@pytest.mark.parametrize("fmt", ["console", "json"])
def test_service_lifecycle(tmp_path, service, fmt):
    result = _run(tmp_path, service, "--once", LOG_FORMAT=fmt)
    assert result.returncode == 0
    first, last = result.stdout.splitlines()
    _event(first, fmt, service, "info", "started")
    if service == "backend":
        _event(last, fmt, service, "info", "stopped")
        _server_messages(result.stderr)
    else:
        _event(last, fmt, service, "info", "exited")
        assert result.stderr == ""


@pytest.mark.parametrize("service", WORKERS)
def test_worker_without_once_reports_missing_loop(tmp_path, service):
    result = _run(tmp_path, service)
    assert result.returncode == 0 and result.stderr == ""
    first, last = result.stdout.splitlines()
    _event(first, "json", service, "info", "started")
    _event(last, "json", service, "warning", "not_implemented")


@pytest.mark.parametrize("service", SERVICES)
@pytest.mark.parametrize("key", ["APP_ENV", "LOG_FORMAT", "LOG_LEVEL"])
def test_bad_settings_exit_without_input(tmp_path, service, key):
    result = _run(tmp_path, service, "--once", **{key: "sample/bad"})
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr.splitlines() == [f"{service}: startup_failed"]


@pytest.mark.parametrize("service", WORKERS)
def test_invalid_cli_never_echoes_arguments(tmp_path, service):
    result = _run(tmp_path, service, "--sample/bad")
    assert result.returncode == 2
    assert result.stdout == ""
    assert result.stderr.splitlines() == [f"{service}: invalid_arguments"]


@pytest.mark.parametrize("key", ["DATABASE_URL", "REDIS_URL"])
def test_bad_resource_configuration_stops_backend(tmp_path, key):
    result = _run(tmp_path, "backend", **{key: "sample/bad"})
    assert result.returncode == 3 and result.stdout == ""
    _server_messages(result.stderr, failed=True)


@pytest.mark.parametrize("service", SERVICES)
def test_unreadable_settings_file(tmp_path, service):
    (tmp_path / ".env").write_bytes(b"APP_NAME=sample/bad\xff")
    result = _run(tmp_path, service, "--once")
    assert result.returncode == 1 and result.stdout == ""
    assert result.stderr.splitlines() == [f"{service}: startup_failed"]


def test_shutdown_failure_is_reported_without_traceback(tmp_path):
    result = _run(tmp_path, "backend", backend=FAIL_SHUTDOWN + BACKEND)
    # 测试驱动把 shutdown_failed 信号转成 3，不能据此推断生产命令的退出码。
    assert result.returncode == 3
    (line,) = result.stdout.splitlines()
    _event(line, "json", "backend", "info", "started")
    _server_messages(result.stderr, shutdown_failed=True)


def test_log_submission_failure_does_not_stop_backend(tmp_path):
    # 在子进程内模拟线程池拒收，启停各丢一条日志，不能误报为服务故障。
    reject = """
import asyncio
from app.core.logging import log_output_failures

def unavailable(*args, **kwargs):
    raise RuntimeError("sample/bad")

asyncio.BaseEventLoop.run_in_executor = unavailable
"""
    result = _run(
        tmp_path, "backend", backend=reject + BACKEND + "assert log_output_failures() == 2"
    )
    assert result.returncode == 0 and result.stdout == ""
    _server_messages(result.stderr)
