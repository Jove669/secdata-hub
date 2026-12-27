"""读取 Compose 状态，等待本次目标容器健康。应用就绪须另验。"""

import json
import subprocess
import sys
import time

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


def wait_healthy(targets: tuple[str, ...], deadline: float) -> None:
    previous = None
    confirming = False
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        # --all 保留已停止的目标。命令失败时，即使已经输出健康行也不解析。
        result = subprocess.run(
            [*COMPOSE, "ps", "--all", "--format", "json", *targets],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=remaining,
        )
        containers, waiting = snapshot(result.stdout, targets)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        if previous is not None and previous != containers:
            raise HealthError("container_changed")
        previous = containers
        # 全部健康后立即复查，避免仅凭前一次快照报告成功。
        if confirming:
            if waiting:
                raise HealthError("recheck_failed")
            return
        if waiting:
            time.sleep(min(2, remaining))
        else:
            confirming = True


def main(targets: tuple[str, ...]) -> int:
    if targets not in (DEPENDENCIES, (*DEPENDENCIES, "backend")):
        return 2
    started = time.monotonic()
    service = "all"
    code = 6
    try:
        wait_healthy(targets, started + 90)
    except (subprocess.TimeoutExpired, TimeoutError):
        code, reason = 7, "timeout"
    except subprocess.CalledProcessError as exc:
        reason = f"query_failed status={exc.returncode}"
    except OSError:
        reason = "query_unavailable"
    except (ValueError, RecursionError):
        reason = "invalid_json"
    except HealthError as exc:
        reason, service = exc.reason, exc.service
    else:
        return 0
    elapsed = time.monotonic() - started
    print(
        f"[dev] stage=health service={service} reason={reason} elapsed={elapsed:.1f}s "
        "请核对目标容器与健康检查，保留现有资源"
    )
    return code


if __name__ == "__main__":
    raise SystemExit(main(tuple(sys.argv[1:])))
