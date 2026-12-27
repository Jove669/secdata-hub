"""在本次启动的截止时间内等待容器健康，API 模式额外核验就绪。"""

import json
import re
import subprocess
import time
from pathlib import Path

DEPENDENCIES = ("postgres", "redis")
COMPOSE = (
    "docker",
    "compose",
    "--env-file",
    ".env",
    "--env-file",
    ".env.postgres",
    "-f",
    "deploy/docker-compose.yml",
)


class HealthError(Exception):
    """只携带固定原因和已验证的服务名，禁止带出 Compose 原文。"""

    def __init__(self, reason: str, service: str = "all"):
        self.reason = reason
        self.service = service


def unique_fields(pairs: list[tuple]) -> dict:
    # 默认解析器会用后一项覆盖前一项，重复的 Health 字段可能掩盖异常。
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise HealthError("duplicate_field")
    return fields


def reject_constant(_value: str) -> None:
    # Python 默认接受 NaN、Infinity 等非标准值，不能把这种输出当作有效 JSON。
    raise ValueError


def snapshot(output: bytes, targets: tuple[str, ...]) -> tuple[dict[str, str], bool]:
    # Compose 版本不同，可能返回一个 JSON 数组或每个容器一行 JSON。
    decoder = json.JSONDecoder(object_pairs_hook=unique_fields, parse_constant=reject_constant)
    data = output.decode("utf8").strip()
    if data.startswith("["):
        rows = decoder.decode(data)
    else:
        rows = [decoder.decode(line) for line in data.split("\n") if line.strip()]

    containers = {}
    waiting = False
    for row in rows:
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("Service"), str)
            or not row["Service"]
        ):
            raise HealthError("invalid_row")
        service = row["Service"]
        if service not in targets:
            continue
        if service in containers:
            raise HealthError("duplicate_service", service)
        if row.get("Project") != "secdata-hub" or row.get("Name") != f"secdata-{service}":
            raise HealthError("wrong_target", service)
        container_id = row.get("ID")
        if (
            not isinstance(container_id, str)
            or not container_id.strip()
            or container_id in containers.values()
        ):
            raise HealthError("invalid_id", service)
        containers[service] = container_id

        # 处于 starting 时仍要查完其他目标，不能让一个正在启动的服务掩盖另一个故障。
        if row.get("State") != "running":
            raise HealthError("not_running", service)
        health = row.get("Health")
        if health == "starting":
            waiting = True
        elif health != "healthy":
            raise HealthError("not_healthy", service)

    for service in targets:
        if service not in containers:
            raise HealthError("missing_service", service)
    return containers, waiting


def remaining(deadline: float) -> float:
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise TimeoutError
    return seconds


def api_ready(container_id: str, deadline: float) -> bool:
    # 禁止把容器名、短 ID 或命令选项传给 exec。目标必须来自本轮健康查询。
    if not re.fullmatch(r"[0-9a-f]{64}", container_id):
        raise HealthError("invalid_id", "backend")
    source = Path(__file__).with_name("probe_dev_ready.py").read_bytes()
    try:
        result = subprocess.run(
            ["docker", "exec", "-i", container_id, "python", "-I", "-S", "-"],
            input=source,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=min(3, remaining(deadline)),
        )
    except subprocess.TimeoutExpired:
        # 单次探测可以重试，但不能借重试重置整个阶段的时钟。
        remaining(deadline)
        return False
    except (subprocess.CalledProcessError, OSError) as exc:
        status = exc.returncode if isinstance(exc, subprocess.CalledProcessError) else "unavailable"
        if status in (-2, 130):
            raise KeyboardInterrupt from None
        raise HealthError(f"probe_failed status={status}", "backend") from None
    remaining(deadline)
    marker = result.stdout.strip()
    if marker not in (b"ready", b"retry"):
        raise HealthError("invalid_response", "backend")
    return marker == b"ready"


def wait_healthy(
    targets: tuple[str, ...], deadline: float, previous: dict[str, str] | None = None
) -> dict[str, str]:
    confirming = False
    while True:
        # --all 保留已停止的目标，--no-trunc 保留跨阶段核对和容器内探测所需的完整 ID。
        result = subprocess.run(
            [*COMPOSE, "ps", "--all", "--no-trunc", "--format", "json", *targets],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=remaining(deadline),
        )
        containers, waiting = snapshot(result.stdout, targets)
        remaining(deadline)
        if "backend" in targets and not re.fullmatch(r"[0-9a-f]{64}", containers["backend"]):
            raise HealthError("invalid_id", "backend")
        # 进入 API 阶段时可以新增 backend，已通过检查的数据库容器不能被替换。
        if previous is not None and not previous.items() <= containers.items():
            raise HealthError("container_changed")
        previous = containers
        if confirming:
            if waiting:
                raise HealthError("recheck_failed")
            return containers
        if not waiting and "backend" in targets:
            waiting = not api_ready(containers["backend"], deadline)
        if waiting:
            time.sleep(min(2, remaining(deadline)))
        else:
            # 就绪响应后再查一次全部容器，避免沿用已经失效的成功结果。
            confirming = True
