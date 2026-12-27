"""开发启动前只读探测 Docker 能力，不读取项目凭证或启动服务。"""

import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4


def probe(directory: Path, *args: str) -> bytes:
    # 保留用户选择的 Docker 目标。隔离 Compose 的文件、项目名等宿主覆盖。
    env = {
        k: v for k, v in os.environ.items() if not k.upper().startswith(("COMPOSE_", "SDH_PROBE_"))
    }
    try:
        result = subprocess.run(
            ["docker", *args],
            cwd=directory,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=10,
            check=True,
        )
    except (FileNotFoundError, PermissionError):
        # CLI 在检查后消失或不可执行。临时文件的读写故障仍归内部错误。
        print("[dev] stage=tools reason=docker_unavailable 请检查 Docker CLI 和执行权限")
        raise SystemExit(3) from None
    return result.stdout.strip()


def check_compose(directory: Path) -> None:
    # 两个文件各提供一个必需值。仅支持最后一个 --env-file 的插件不能通过。
    (directory / "first.env").write_text("SDH_PROBE_IMAGE=probe\n", encoding="utf8")
    (directory / "second.env").write_text("SDH_PROBE_TAG=local\n", encoding="utf8")
    (directory / "probe.yml").write_text(
        'services:\n  probe:\n    image: "${SDH_PROBE_IMAGE:?}:${SDH_PROBE_TAG:?}"\n',
        encoding="utf8",
    )
    project = (
        "compose",
        "-p",
        f"sdh-probe-{uuid4().hex}",
        "--env-file",
        "first.env",
        "--env-file",
        "second.env",
        "-f",
        "probe.yml",
    )
    probe(directory, *project, "config", "--quiet")
    config = json.loads(probe(directory, *project, "config", "--format", "json"))
    try:
        image = config["services"]["probe"]["image"]
    except (KeyError, TypeError):
        # JSON 合法但缺少需要的结构，同样无法证明插件支持所需格式。
        raise ValueError from None
    if image != "probe:local":
        raise ValueError
    digest = probe(directory, *project, "config", "--hash=*").split()
    if len(digest) != 2 or digest[0] != b"probe" or len(digest[1]) != 64:
        raise ValueError
    # 随机项目没有容器。只验证命令接受所需参数，实际服务字段由启动后的状态检查核对。
    output = probe(directory, *project, "ps", "--all", "--no-trunc", "--format", "json", "probe")
    if output and json.loads(output) != []:
        raise ValueError


def main() -> int:
    started = monotonic()
    reason = "daemon_unavailable"
    try:
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            if not probe(directory, "version", "--format", "{{.Server.Version}}"):
                raise ValueError
            reason = "compose_unavailable"
            if not probe(directory, "compose", "version", "--short"):
                raise ValueError
            reason = "compose_capability"
            check_compose(directory)
    except (
        subprocess.CalledProcessError,
        subprocess.TimeoutExpired,
        ValueError,
    ) as exc:
        # 不转发 Docker 错误、配置、上下文地址或异常正文。
        status = exc.returncode if isinstance(exc, subprocess.CalledProcessError) else "invalid"
        if status in (-2, 130):
            return 130
        if isinstance(exc, subprocess.TimeoutExpired):
            status = "timeout"
        elapsed = monotonic() - started
        print(
            f"[dev] stage=tools reason={reason} status={status} elapsed={elapsed:.1f}s "
            "请核对 Docker 目标、权限及 Compose 插件"
        )
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
