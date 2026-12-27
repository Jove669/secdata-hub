"""仅在临时工作区拦截 ps 和时钟，运行真实健康检查，禁止连接 Docker。"""

import json
import runpy
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

clock = 0.0


def record(event):
    with open("calls", "a", encoding="utf8") as log:
        print(event, file=log)


def sleep(seconds):
    global clock
    clock += seconds
    record(f"sleep {seconds:g}")


def query(command, *, stdin, stdout, stderr, check, timeout):
    global clock
    assert command == [
        "docker",
        "compose",
        "--env-file",
        ".env",
        "--env-file",
        ".env.postgres",
        "-f",
        "deploy/docker-compose.yml",
        "ps",
        "--all",
        "--format",
        "json",
        *sys.argv[1:],
    ]
    assert stdin == stderr == subprocess.DEVNULL and stdout == subprocess.PIPE
    assert check and timeout == 90 - clock > 0
    record("ps " + " ".join(sys.argv[1:]))
    step = steps.pop(0)
    clock += step.get("elapsed", 0)
    data = step["output"].encode()
    if step.get("timeout"):
        raise subprocess.TimeoutExpired(command, timeout, output=data, stderr=b"sample-error")
    if step.get("error"):
        raise subprocess.CalledProcessError(18, command, output=data, stderr=b"sample-error")
    return subprocess.CompletedProcess(command, 0, data, b"sample-error")


if __name__ == "__main__":
    steps = json.loads(Path("steps.json").read_text(encoding="utf8"))
    with (
        patch("subprocess.run", query),
        patch("time.monotonic", lambda: clock),
        patch("time.sleep", sleep),
    ):
        runpy.run_path("scripts/real_health.py", run_name="__main__")
