"""仅在测试工作区拦截 Docker 命令。真实预检仍负责组装参数、解析和处理错误。"""

import os
import runpy
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

_run = subprocess.run


def fake_run(command, *, cwd, env, stdin, stdout, stderr, timeout, check):
    assert check and timeout == 10 and stdin == stderr == subprocess.DEVNULL
    assert stdout == subprocess.PIPE and command[0] == "docker"
    assert env["DOCKER_CONTEXT"] == "sample-context"
    assert not any(k.startswith(("COMPOSE_", "SDH_PROBE_")) for k in env)
    assert cwd != Path.cwd() and not (cwd / ".env").exists()
    Path("directory").write_text(str(cwd), encoding="utf8")
    if command[1:] == ["version", "--format", "{{.Server.Version}}"]:
        stage, data = "daemon", b"27.0"
    elif command[1:] == ["compose", "version", "--short"]:
        stage, data = "plugin", b"2.30"
    else:
        assert command[1:3] == ["compose", "-p"] and command[3].startswith("sdh-probe-")
        assert command[4:10] == [
            "--env-file",
            "first.env",
            "--env-file",
            "second.env",
            "-f",
            "probe.yml",
        ]
        assert (cwd / "first.env").read_text().strip() == "SDH_PROBE_IMAGE=probe"
        assert (cwd / "second.env").read_text().strip() == "SDH_PROBE_TAG=local"
        assert "${SDH_PROBE_IMAGE:?}:${SDH_PROBE_TAG:?}" in (cwd / "probe.yml").read_text()
        stage, data = {
            ("config", "--quiet"): ("quiet", b""),
            ("config", "--hash=*"): ("hash", b"probe " + b"a" * 64),
            ("config", "--format", "json"): (
                "json",
                b'{"services":{"probe":{"image":"probe:local"}}}',
            ),
            ("ps", "--all", "--no-trunc", "--format", "json", "probe"): ("ps", b"[]"),
        }[tuple(command[10:])]
    with open("calls", "a") as log:
        print(stage, file=log)
    case = os.environ["CASE"]
    if case == "daemon":
        # 真实子进程先输出貌似有效的版本号再失败。既要检查退出码，也不能转发原始错误。
        return _run(
            [
                sys.executable,
                "-c",
                "import sys; print('27.0'); print('sample-error', file=sys.stderr); sys.exit(19)",
            ],
            cwd=cwd,
            env=env,
            stdin=stdin,
            stdout=stdout,
            stderr=stderr,
            timeout=timeout,
            check=check,
        )
    if case == stage:
        raise subprocess.CalledProcessError(19, command, output=data, stderr=b"sample-error")
    if case == "internal":
        raise RuntimeError("sample-internal")
    if case == "lost_cli":
        raise FileNotFoundError("sample-path")
    if case == "timeout" and stage == "daemon":
        raise subprocess.TimeoutExpired(command, timeout, stderr=b"sample-timeout")
    data = {
        ("empty", "daemon"): b"",
        ("bad_json", "json"): b"sample-invalid",
        ("bad_shape", "json"): b'{"services": []}',
        ("wrong_image", "json"): b'{"services":{"probe":{"image":"sample-wrong"}}}',
        ("bad_ps", "ps"): b"sample-ps",
        ("empty_ps", "ps"): b"",
    }.get((case, stage), data)
    return subprocess.CompletedProcess(command, 0, data, b"sample-error")


if __name__ == "__main__":
    with patch("subprocess.run", fake_run):
        runpy.run_path("scripts/real_tools.py", run_name="__main__")
