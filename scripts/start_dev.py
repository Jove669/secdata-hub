"""dev.sh 的启动流程，依次准备镜像、启动目标、查询健康与就绪。"""

import json
import os
import subprocess
import time

from check_dev_config import check_delivery
from check_dev_health import COMPOSE, DEPENDENCIES, HealthError, remaining, wait_healthy
from check_dev_resources import Conflict, inventory, pin_target, service_hashes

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


def control(command: tuple[str, ...], deadline: float) -> None:
    try:
        subprocess.run(
            list(command),
            env={**os.environ, "COMPOSE_REMOVE_ORPHANS": "0"},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            check=True,
            timeout=remaining(deadline),
        )
    except subprocess.CalledProcessError as exc:
        # 预检释放端口后仍可能被抢占。只匹配已知原因，绝不转发命令原文。
        if exc.returncode in (-2, 130):
            raise KeyboardInterrupt from None
        error = (exc.stderr or b"").lower()
        if (command[1] == "start" or command[len(COMPOSE)] == "up") and any(
            token in error
            for token in (
                b"port is already allocated",
                b"address already in use",
                b"ports are not available",
                b"already in use by container",
                b"incorrect label",
            )
        ):
            raise Conflict("resource_busy") from None
        raise
    remaining(deadline)


def start(with_api: bool) -> int:
    stage, service = "resources", "dependencies"
    started = time.monotonic()
    try:
        pin_target(started + 10)
        stage = "config"
        try:
            validate_config()
        except subprocess.CalledProcessError as exc:
            if exc.returncode in (-2, 130):
                raise KeyboardInterrupt from None
            raise ValueError from None
        except Exception:
            raise ValueError from None

        stage = "resources"
        targets = (*DEPENDENCIES, "backend") if with_api else DEPENDENCIES
        deadline = time.monotonic() + 30
        hashes = service_hashes(deadline)
        known, storage = inventory(targets, hashes, deadline)
        phases = [DEPENDENCIES]
        if with_api:
            phases.append(("backend",))
        for services in phases:
            backend = services == ("backend",)
            service = "backend" if backend else "dependencies"
            missing = tuple(s for s in services if s not in known)
            if missing:
                stage = "image"
                started = time.monotonic()
                prepare = (
                    ("build", "backend") if backend else ("pull", "--policy", "missing", *missing)
                )
                control((*COMPOSE, *prepare), started + IMAGE_SECONDS)
                elapsed = time.monotonic() - started
                print(f"[dev] stage=image service={service} elapsed={elapsed:.1f}s")

            # 长时间拉取后重新检查。创建与启动分开，避免直接运行中途出现的陌生容器。
            stage = "resources"
            started = time.monotonic()
            deadline = started + STAGE_SECONDS
            if service_hashes(deadline) != hashes or inventory(targets, hashes, deadline) != (
                known,
                storage,
            ):
                raise Conflict("resources_changed")
            if missing:
                stage = "start"
                options = ("--no-deps",) if backend else ()
                control(
                    (
                        *COMPOSE,
                        "up",
                        "--no-start",
                        "--no-build",
                        "--pull",
                        "never",
                        "--no-recreate",
                        *options,
                        *missing,
                    ),
                    deadline,
                )
                stage = "resources"
                created, after = inventory(targets, hashes, deadline)
                if not storage.items() <= after.items():
                    raise Conflict("storage_changed")
                storage = after
                if (
                    not known.items() <= created.items()
                    or created.keys() != known.keys() | set(missing)
                    or any(created[name][1] != "created" for name in missing)
                ):
                    raise Conflict("resources_changed")
                known = created

            # 已运行的只复核。停止的按核准 ID 启动，名称被重用也不会启动另一个容器。
            stage = "start"
            for name in services:
                identity, state = known[name]
                if state != "running":
                    control(("docker", "start", identity), deadline)
                    known[name] = (identity, "running")
            stage = "health"
            active = targets if backend else DEPENDENCIES
            expected = {name: known[name][0] for name in active}
            wait_healthy(active, deadline, expected)
            remaining(deadline)
            print(f"[dev] stage=health service={service} elapsed={time.monotonic() - started:.1f}s")
    except KeyboardInterrupt:
        code, reason = 130, "interrupted"
    except Conflict as exc:
        code, reason = 8, str(exc)
    except (subprocess.TimeoutExpired, TimeoutError):
        code, reason = 7, "timeout"
    except (subprocess.CalledProcessError, OSError) as exc:
        status = exc.returncode if isinstance(exc, subprocess.CalledProcessError) else "unavailable"
        if status in (-2, 130):
            code, reason = 130, "interrupted"
        else:
            query = stage in ("resources", "health")
            code = 6 if query else 5
            reason = "query_failed" if query else "command_failed"
            reason += f" status={status}"
    except (ValueError, RecursionError, TypeError, KeyError, AttributeError):
        code, reason = (4, "invalid_config") if stage == "config" else (6, "invalid_json")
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
