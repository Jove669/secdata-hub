"""在临时工作区拦截 Docker、HTTP 和时钟，执行实际启动与探测脚本。"""

import importlib
import io
import json
import os
import runpy
import subprocess
from contextlib import redirect_stdout
from email.message import Message
from pathlib import Path
from unittest.mock import patch

clock = 0.0
deadline = 0.0
owned = {}
prefix = [
    "docker",
    "compose",
    "--env-file",
    ".env",
    "--env-file",
    ".env.postgres",
    "-f",
    "deploy/docker-compose.yml",
]


def record(event):
    with open("calls", "a", encoding="utf8") as log:
        print(event, file=log)


def sleep(seconds):
    global clock
    clock += seconds
    record(f"sleep {seconds:g}")


def probe(step):
    # 运行发送给容器的真实 Python 文件，只替换底层 HTTP 连接，不开端口。
    output = io.StringIO()
    with (
        patch("http.client.HTTPConnection") as client,
        patch("signal.alarm", create=True),
        redirect_stdout(output),
    ):
        connection = client.return_value
        response = connection.getresponse.return_value
        response.status = step["http"]
        response.headers = Message()
        response.headers["Content-Type"] = step.get("mime", "application/json")
        body = step.get("body", "").encode()
        response.headers["Content-Length"] = step.get("length", str(len(body)))
        for key, value in step.get("headers", {}).items():
            response.headers[key] = value
        response.length = step.get("left", 0)
        response.read.return_value = body
        if step.get("refused"):
            connection.request.side_effect = ConnectionRefusedError("sample-refused")
        if step.get("slow"):
            response.read.side_effect = TimeoutError("sample-read")
        runpy.run_path("scripts/probe_dev_ready.py", run_name="__main__")
        client.assert_called_once_with("127.0.0.1", 8000, timeout=3)
        connection.request.assert_called_once_with("GET", "/readyz")
        connection.close.assert_called_once()
    return output.getvalue().encode()


def command(args, *, stdout, stderr, check, timeout, stdin=None, input=None, env=None):
    global clock, deadline
    assert check
    if args[:2] == ["docker", "start"]:
        assert stderr == subprocess.PIPE and stdout == stdin == subprocess.DEVNULL
        assert timeout == deadline - clock > 0 and len(args) == 3
        name = next(k for k, v in owned.items() if v == (args[2], "created"))
        owned[name] = (args[2], "running")
        return subprocess.CompletedProcess(args, 0)
    assert stderr == (subprocess.PIPE if env else subprocess.DEVNULL)
    if args[:2] == ["docker", "exec"]:
        assert args == ["docker", "exec", "-i", "b" * 64, "python", "-I", "-S", "-"]
        assert input == Path("scripts/probe_dev_ready.py").read_bytes()
        assert stdout == subprocess.PIPE and timeout == min(3, deadline - clock) > 0
        record("probe")
        step = steps.pop(0)
        data = probe(step) if "http" in step else step["output"].encode()
    else:
        assert args[:8] == prefix and stdin == subprocess.DEVNULL
        op, *options = args[8:]
        if op in ("pull", "build", "up"):
            assert env["COMPOSE_REMOVE_ORPHANS"] == "0"
        assert stdout == (subprocess.PIPE if op in ("config", "ps") else subprocess.DEVNULL)
        if op == "config":
            assert options == ["--format", "json"] and timeout == 10
        if Path("config.json").exists():
            # TC-DEV-003 使用真实配置校验器。非零退出时即使已有 JSON 也不能继续。
            record(op)
            if op == "config":
                data = Path("config.json").read_bytes()
                step = {"error": os.environ["FAKE_RESULT"] != "0"}
            else:
                assert op in ("pull", "up") and options[-2:] == ["postgres", "redis"]
                step, data = {"error": op == "up"}, b""
        elif op == "ps":
            assert options[:4] == ["--all", "--no-trunc", "--format", "json"]
            assert timeout == deadline - clock > 0
            record("ps " + " ".join(options[4:]))
            step = steps.pop(0)
            data = step["output"].encode()
        else:
            record(" ".join(args[8:]))
            if op in ("pull", "build"):
                assert timeout == 600
            if op == "up":
                assert timeout == 90
                deadline = clock + 90
                for name in ("backend",) if "--no-deps" in options else ("postgres", "redis"):
                    assert name not in owned
                    owned[name] = ("b" * 64 if name == "backend" else f"sample-{name}", "created")
            step = commands.get(op + ":" + options[-1], {})
            data = b'{"services":{}}'
    clock += step.get("elapsed", 0)
    if step.get("timeout"):
        raise subprocess.TimeoutExpired(args, timeout, output=data, stderr=b"sample-error")
    if step.get("error"):
        raise subprocess.CalledProcessError(18, args, output=data, stderr=b"sample-error")
    return subprocess.CompletedProcess(args, 0, data, b"sample-error")


def start(with_api):
    global steps, commands
    # Windows 上 SQLAlchemy 导入时会查询系统版本，先完成导入，避免把它当作 Docker。
    launcher = importlib.import_module("real_start")
    scenario = Path("steps.json")
    plan = json.loads(scenario.read_text(encoding="utf8")) if scenario.exists() else {}
    steps, commands = plan.get("steps", []), plan.get("commands", {})
    with (
        # 001～008 的场景固定为干净工作区。独立归属用例运行真实检查器。
        patch.object(launcher, "pin_target"),
        patch.object(launcher, "service_hashes", return_value={}),
        patch.object(launcher, "inventory", side_effect=lambda *args: (owned.copy(), {})),
        patch("subprocess.run", command),
        patch("time.monotonic", lambda: clock),
        patch("time.sleep", sleep),
    ):
        return launcher.start(with_api)
