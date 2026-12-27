"""开发启动的只读归属检查。Docker 返回值仅在内存中比较，不打印检查对象。"""

import hashlib
import json
import os
import re
import socket
import subprocess
from pathlib import Path

from check_dev_health import COMPOSE, HealthError, reject_constant, remaining, unique_fields

PROJECT = "secdata-hub"
PREFIX = "com.docker.compose."
WORKSPACE = "io.secdata.workspace"
NETWORK = f"{PROJECT}_default"
VOLUMES = {"postgres": "/var/lib/postgresql/data", "redis": "/data"}
PORTS = {"postgres": ("127.0.0.1", 5432), "redis": ("127.0.0.1", 6379), "backend": ("", 8000)}


class Conflict(Exception):
    """只传递固定的安全原因码。"""


def query(deadline: float, *args: str) -> str:
    result = subprocess.run(
        ["docker", *args],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=True,
        timeout=remaining(deadline),
    )
    remaining(deadline)
    return result.stdout.decode("utf8").strip()


def pin_target(deadline: float) -> None:
    # 在 dev.sh 的独立 Python 进程中固定端点。后续切换默认 context 不能改变目标。
    host = os.environ.get("DOCKER_HOST")
    if not host or os.environ.get("DOCKER_CONTEXT"):
        host = query(deadline, "context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
    if not host.startswith(("unix:///", "npipe:////./pipe/")) or "\n" in host:
        raise Conflict("nonlocal_target")
    os.environ.pop("DOCKER_CONTEXT", None)
    os.environ["DOCKER_HOST"] = host
    os.environ["COMPOSE_PROJECT_NAME"] = PROJECT
    os.environ["COMPOSE_REMOVE_ORPHANS"] = "0"
    # 固定项目名不足以区分两份克隆。只标记目录摘要，标签里不加入配置和密码。
    root = os.path.normcase(str(Path.cwd().resolve()))
    os.environ["SDH_WORKSPACE"] = hashlib.sha256(root.encode()).hexdigest()


def service_hashes(deadline: float) -> dict[str, str]:
    hashes = {}
    for line in query(deadline, *COMPOSE[1:], "config", "--hash=*").splitlines():
        service, digest = line.split()
        if service in hashes or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError
        hashes[service] = digest
    if hashes.keys() != PORTS.keys():
        raise ValueError
    return hashes


def inspect(deadline: float, kind: str, name: str) -> dict:
    data = query(deadline, kind, "inspect", name)
    (item,) = json.loads(data, object_pairs_hook=unique_fields, parse_constant=reject_constant)
    if not isinstance(item, dict):
        raise ValueError
    return item


def check_labels(labels: dict, kind: str, key: str) -> None:
    if not isinstance(labels, dict) or any(
        labels.get(label) != expected
        for label, expected in {
            PREFIX + "project": PROJECT,
            PREFIX + kind: key,
            WORKSPACE: os.environ["SDH_WORKSPACE"],
        }.items()
    ):
        raise Conflict(f"{kind}_owner")


def check_storage(deadline: float) -> tuple[dict[str, str], set[str]]:
    present = {}
    endpoints = set()
    for kind, keys in (("volume", ("postgres-data", "redis-data")), ("network", ("default",))):
        # 先确认列表查询成功。inspect 失败可能是权限不足，不能据此判定资源不存在。
        names = query(deadline, kind, "ls", "--format", "{{.Name}}").splitlines()
        for key in keys:
            name = f"{PROJECT}_{key}"
            if name not in names:
                continue
            item = inspect(deadline, kind, name)
            check_labels(item.get("Labels"), kind, key)
            if (
                names.count(name) != 1
                or item["Name"] != name
                or item["Driver"] != ("local" if kind == "volume" else "bridge")
                or item.get("Options")
            ):
                raise Conflict(f"{kind}_config")
            # 没有容器时也要保留卷的创建时间，避免拉取镜像期间旧卷消失后初始化空卷。
            marker = item["CreatedAt" if kind == "volume" else "Id"]
            if not isinstance(marker, str) or not marker:
                raise ValueError
            present[name] = marker
            if kind == "network":
                endpoints = set(item["Containers"])
    return present, endpoints


def check_port(service: str) -> None:
    # 只尝试短暂绑定，不 listen，不抢占已有进程。释放后仍可能被别人占用。
    host, port = PORTS[service]
    with socket.socket() as sock:
        try:
            sock.bind((host, port))
        except OSError:
            raise Conflict("port_unavailable") from None


def check_container(item: dict, service: str, digest: str, storage: dict[str, str]) -> None:
    labels = item["Config"]["Labels"]
    check_labels(labels, "service", service)
    deploy = Path.cwd().resolve() / "deploy"
    if (
        labels.get(PREFIX + "project.working_dir") != str(deploy)
        or labels.get(PREFIX + "project.config_files") != str(deploy / "docker-compose.yml")
        or labels.get(PREFIX + "config-hash") != digest
        or labels.get(PREFIX + "oneoff") != "False"
    ):
        raise Conflict("service_config")
    if NETWORK not in storage or set(item["NetworkSettings"]["Networks"]) != {NETWORK}:
        raise Conflict("network_attachment")
    if item["State"]["Status"] == "running":
        attached = item["NetworkSettings"]["Networks"][NETWORK]
        if attached.get("NetworkID") != storage[NETWORK]:
            raise Conflict("network_attachment")
    mounts = item["Mounts"]
    if service in VOLUMES:
        volume = f"{PROJECT}_{service}-data"
        if (
            volume not in storage
            or len(mounts) != 1
            or mounts[0].get("Type") != "volume"
            or mounts[0].get("Name") != volume
            or mounts[0].get("Destination") != VOLUMES[service]
            or mounts[0].get("RW") is not True
        ):
            raise Conflict("volume_attachment")
    elif mounts:
        raise Conflict("unexpected_mount")
    host, port = PORTS[service]
    binding = {f"{port}/tcp": [{"HostIp": host, "HostPort": str(port)}]}
    if item["HostConfig"]["PortBindings"] != binding:
        raise Conflict("port_binding")


def inventory(
    targets: tuple[str, ...], hashes: dict[str, str], deadline: float
) -> tuple[dict[str, tuple[str, str]], dict[str, str]]:
    storage, endpoints = check_storage(deadline)
    # 按固定名称和项目服务双向查找，包括已停止的容器。只 inspect 相关目标。
    fields = (
        '[{{json .ID}},{{json .Names}},{{json (.Label "com.docker.compose.project")}},'
        '{{json (.Label "com.docker.compose.service")}}]'
    )
    rows = query(deadline, "container", "ls", "--all", "--no-trunc", "--format", fields)
    found = {}
    for row in rows.splitlines():
        identity, name, project, service = json.loads(row)
        # 默认模式不看 backend 健康，但同一网络上的端点仍须核实归属。
        if (
            identity not in endpoints
            and name not in {f"secdata-{s}" for s in targets}
            and not (project == PROJECT and service in targets)
        ):
            continue
        if (
            project != PROJECT
            or service not in PORTS
            or name != f"secdata-{service}"
            or service in found
            or not re.fullmatch("[0-9a-f]{64}", identity)
        ):
            raise Conflict("container_owner")
        item = inspect(deadline, "container", identity)
        if item["Id"] != identity or item["Name"] != "/" + name:
            raise Conflict("container_changed")
        check_container(item, service, hashes[service], storage)
        endpoints.discard(identity)
        if service not in targets:
            continue
        state = item["State"]["Status"]
        if state not in {"running", "created", "exited"}:
            raise HealthError("not_running", service)
        found[service] = (identity, state)
    if endpoints:
        raise Conflict("network_shared")
    for service in VOLUMES:
        volume = f"{PROJECT}_{service}-data"
        if volume not in storage:
            continue
        # 同名卷本身归属正确，也不能允许第二个数据库进程共写同一份文件。
        users = query(
            deadline,
            "container",
            "ls",
            "--all",
            "--no-trunc",
            "--quiet",
            "--filter",
            f"volume={volume}",
        ).splitlines()
        if users != ([found[service][0]] if service in found else []):
            raise Conflict("volume_shared")
    for service in targets:
        if service not in found or found[service][1] != "running":
            check_port(service)
    return found, storage
