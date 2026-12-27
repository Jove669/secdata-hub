"""dev.sh 的启动流程，依次准备镜像、启动目标、查询健康与就绪。"""

import json
import os
import subprocess
import time

from check_dev_config import check_delivery
from check_dev_health import COMPOSE, DEPENDENCIES, HealthError, remaining, wait_healthy

IMAGE_SECONDS = 600
STAGE_SECONDS = 90


def validate_config() -> None:
    # 展开结果含凭证，只在内存中交给原有校验器。配置命令失败时禁止继续启动。
    result = subprocess.run(
        [*COMPOSE, "config", "--format", "json"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=True,
        timeout=10,
    )
    check_delivery(json.loads(result.stdout)["services"])


def compose(args: tuple[str, ...], deadline: float) -> None:
    subprocess.run(
        [*COMPOSE, *args],
        # 宿主或配置文件可能要求回收不在当前编排中的容器。启动脚本必须保留现场。
        env={**os.environ, "COMPOSE_REMOVE_ORPHANS": "0"},
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
        timeout=remaining(deadline),
    )
    remaining(deadline)


def start(with_api: bool) -> int:
    try:
        validate_config()
    except Exception:
        print("[dev] stage=config reason=invalid_config 请核对配置文件与宿主环境")
        return 4

    previous = None
    service = "dependencies"
    phases = [DEPENDENCIES]
    if with_api:
        phases.append(("backend",))
    try:
        for services in phases:
            backend = services == ("backend",)
            service = "backend" if backend else "dependencies"
            stage = "image"
            started = time.monotonic()
            prepare = (
                ("build", "backend") if backend else ("pull", "--policy", "missing", *services)
            )
            compose(prepare, started + IMAGE_SECONDS)
            print(f"[dev] stage=image service={service} elapsed={time.monotonic() - started:.1f}s")

            # 镜像准备单独计时。启动、等待、探测、最终复核共用同一个阶段截止点。
            stage = "start"
            started = time.monotonic()
            deadline = started + STAGE_SECONDS
            options = ("--no-deps",) if backend else ()
            compose(
                ("up", "-d", "--no-build", "--pull", "never", "--no-recreate", *options, *services),
                deadline,
            )
            stage = "health"
            targets = (*DEPENDENCIES, "backend") if backend else DEPENDENCIES
            previous = wait_healthy(targets, deadline, previous)
            remaining(deadline)
            print(f"[dev] stage=health service={service} elapsed={time.monotonic() - started:.1f}s")
    except (subprocess.TimeoutExpired, TimeoutError):
        code, reason = 7, "timeout"
    except (subprocess.CalledProcessError, OSError) as exc:
        status = exc.returncode if isinstance(exc, subprocess.CalledProcessError) else "unavailable"
        code = 6 if stage == "health" else 5
        reason = "query_failed" if stage == "health" else "command_failed"
        reason += f" status={status}"
    except (ValueError, RecursionError):
        code, reason = 6, "invalid_json"
    except HealthError as exc:
        code, reason, service = 6, exc.reason, exc.service
    else:
        return 0
    elapsed = time.monotonic() - started
    print(
        f"[dev] stage={stage} service={service} reason={reason} elapsed={elapsed:.1f}s "
        "请核对本次目标与服务状态，保留现有资源"
    )
    return code


if __name__ == "__main__":
    # 只能由 dev.sh 在工作目录、参数、工具和配置文件预检之后调用。
    raise SystemExit("请从 scripts/dev.sh 启动")
