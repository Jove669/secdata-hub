"""仅供临时测试工作区使用。把模拟的守护进程状态留给下一次独立启动。"""

import json
import os
import signal
import subprocess
from pathlib import Path
from unittest.mock import patch

import real_start
from check_dev_resources import NETWORK, PORTS, PREFIX, PROJECT, VOLUMES, WORKSPACE

scenario = os.environ["CASE"]
state = Path("state.json")
services = json.loads(state.read_text()) if state.exists() else {}
identities = {"postgres": "a" * 64, "redis": "c" * 64, "backend": "b" * 64}


def log(action):
    with open("calls", "a", encoding="utf8") as out:
        print(action, file=out)


def labels(kind, name):
    return {
        PREFIX + "project": PROJECT,
        PREFIX + kind: name,
        WORKSPACE: os.environ["SDH_WORKSPACE"],
    }


def container(name):
    deploy = Path.cwd() / "deploy"
    meta = {
        **labels("service", name),
        PREFIX + "project.working_dir": str(deploy),
        PREFIX + "project.config_files": str(deploy / "docker-compose.yml"),
        PREFIX + "config-hash": "d" * 64,
        PREFIX + "oneoff": "False",
    }
    host, port = PORTS[name]
    mounts = []
    if name in VOLUMES:
        mounts.append(
            {
                "Type": "volume",
                "Name": f"{PROJECT}_{name}-data",
                "Destination": VOLUMES[name],
                "RW": True,
            }
        )
    item = {
        "Name": f"/secdata-{name}",
        "Id": identities[name],
        "State": {"Status": services[name]},
        "Config": {"Labels": meta, "Env": ["sample-private"]},
        "Mounts": mounts,
        "NetworkSettings": {"Networks": {NETWORK: {"NetworkID": "e" * 64}}},
        "HostConfig": {"PortBindings": {f"{port}/tcp": [{"HostIp": host, "HostPort": str(port)}]}},
    }
    if name == "postgres":
        if scenario in ("project.working_dir", "project.config_files", "config-hash", "oneoff"):
            meta[PREFIX + scenario] = "sample-other"
        if scenario == "other":
            meta[WORKSPACE] = "sample-other"
        if scenario == "mount":
            mounts[0]["Name"] = "sample-other"
        if scenario == "binding":
            item["HostConfig"]["PortBindings"] = {}
        if scenario == "detached":
            item["NetworkSettings"]["Networks"] = {}
        if scenario == "network_changed":
            item["NetworkSettings"]["Networks"][NETWORK]["NetworkID"] = "f" * 64
    return item


def fail(args, code=19, message=b""):
    raise subprocess.CalledProcessError(
        code, args, output=b"[]", stderr=b"sample-private " + message
    )


def bind(address):
    assert address in PORTS.values()
    if scenario == "port" and address[1] == 6379:
        raise OSError("sample-private")


def docker(args, *, timeout, check, stdout, stderr, stdin=None, input=None, env=None):
    assert timeout > 0 and check and args[0] == "docker"
    kind, op = args[1:3]
    data = ""
    if kind == "context":
        log("context")
        data = "ssh://sample-private" if scenario == "remote" else "unix:///sample-local"
    else:
        assert os.environ["DOCKER_HOST"] == "unix:///sample-local"
        assert os.environ["COMPOSE_PROJECT_NAME"] == PROJECT
        assert os.environ["COMPOSE_REMOVE_ORPHANS"] == "0"
        assert "DOCKER_CONTEXT" not in os.environ
    if kind == "compose":
        assert tuple(args[:8]) == real_start.COMPOSE
        action, *options = args[8:]
        log(" ".join(args[8:]))
        if action == "config":
            data = (
                '{"services":{}}'
                if options == ["--format", "json"]
                else "\n".join(s + " " + "d" * 64 for s in PORTS)
            )
        elif action == "pull":
            if scenario == "layer":
                fail(args, message=b"Layer already exists")
            if scenario in ("lost", "replaced"):
                state.write_text("{}")
            if scenario == "race":
                services["redis"] = "created"
        elif action == "up":
            assert options[:5] == ["--no-start", "--no-build", "--pull", "never", "--no-recreate"]
            for name in options[5:]:
                if name != "--no-deps":
                    assert name not in services
                    services[name] = "running" if scenario == "concurrent" else "created"
                    state.write_text(json.dumps(services))
                    if scenario == "create":
                        signal.raise_signal(signal.SIGINT)
        elif action == "ps":
            if scenario == "wait":
                signal.raise_signal(signal.SIGINT)
            if scenario == "child":
                fail(args, -2)
            data = json.dumps(
                [
                    {
                        "Service": name,
                        "Project": PROJECT,
                        "Name": f"secdata-{name}",
                        "ID": identities[name],
                        "State": services[name],
                        "Health": "healthy",
                    }
                    for name in options[4:]
                ]
            )
        else:
            assert action == "build" and options == ["backend"]
    elif kind in ("volume", "network"):
        if op == "ls":
            if scenario == "ls_error":
                fail(args)
            data = (
                NETWORK if kind == "network" else "\n".join(f"{PROJECT}_{s}-data" for s in VOLUMES)
            )
            if scenario == "lost" and state.exists() and kind == "volume":
                data = ""
        else:
            assert op == "inspect"
            if scenario == "inspect_error":
                fail(args)
            name = args[-1]
            meta = labels(kind, name.split("_")[1])
            if scenario == kind:
                meta.pop(WORKSPACE)
            data = json.dumps(
                [
                    {
                        "Name": name,
                        "Id": "e" * 64,
                        "CreatedAt": "later"
                        if scenario == "replaced" and state.exists()
                        else "today",
                        "Containers": (
                            {"f" * 64: {}}
                            if scenario == "endpoint"
                            else {identities[s]: {} for s in services if services[s] == "running"}
                        ),
                        "Labels": meta,
                        "Driver": "local" if kind == "volume" else "bridge",
                    }
                ]
            )
    elif kind == "container":
        if op == "ls" and "--filter" in args:
            name = args[-1].split("_")[-1].split("-")[0]
            data = identities[name] if name in services else ""
            if scenario == "shared":
                data += "\n" + "f" * 64
        elif op == "ls":
            assert args[3:6] == ["--all", "--no-trunc", "--format"]
            log("inventory")
            rows = [[identities[s], f"secdata-{s}", PROJECT, s] for s in services]
            if scenario == "name":
                rows[0][2] = "sample-other"
            if scenario == "duplicate":
                rows.append(rows[0])
            data = "\n".join(map(json.dumps, rows))
        else:
            assert op == "inspect"
            data = json.dumps([container(next(s for s in services if identities[s] == args[-1]))])
    elif kind == "start":
        name = next(s for s in services if identities[s] == op)
        assert len(args) == 3 and services[name] in ("created", "exited")
        log("start " + name)
        if scenario == "late":
            fail(args, message=b"port is already allocated")
        if scenario == "failed":
            fail(args)
        services[name] = "running"
        state.write_text(json.dumps(services))
        if scenario == "start":
            signal.raise_signal(signal.SIGINT)
    elif kind == "exec":
        assert args[3] == identities["backend"]
        log("probe")
        if scenario == "probe":
            fail(args, 130)
        data = "ready"
    else:
        assert kind == "context"
    return subprocess.CompletedProcess(args, 0, data.encode(), b"sample-private")


def start(with_api):
    with patch("subprocess.run", docker), patch("socket.socket") as sock:
        sock.return_value.__enter__.return_value.bind.side_effect = bind
        code = real_start.start(with_api)
        sock.return_value.__enter__.return_value.listen.assert_not_called()
        return code
