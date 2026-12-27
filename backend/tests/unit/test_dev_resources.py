"""TC-DEV-009/010。每次执行都从真实 Bash 入口进入，替身只控制 Docker、端口和前置配置。"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.dev_process import bash_path, install_startup, process_env

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def workspace(tmp_path):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    install_startup(scripts)
    shutil.copyfile(ROOT / "scripts/dev.sh", scripts / "dev.sh")
    shutil.copyfile(ROOT / "backend/tests/dev_resources_stub.py", scripts / "start_dev.py")
    (scripts / "check_dev_tools.py").write_text("raise SystemExit(0)")
    (scripts / "check_dev_config.py").write_text("def check_delivery(s): pass")
    for path in (".env", ".env.postgres"):
        (tmp_path / path).write_text("sample-local")
    return tmp_path


def run(workspace, case, expected, *, api=False):
    calls = workspace / "calls"
    calls.write_text("")
    command = "docker() { return 99; }; source scripts/dev.sh"
    result = subprocess.run(
        [bash_path(), "-c", command, "scripts/dev.sh", *(["--with-api"] if api else [])],
        cwd=workspace,
        env={
            **process_env(),
            "CASE": case,
            "DOCKER_CONTEXT": "sample-context",
            "COMPOSE_PROJECT_NAME": "sample-other",
            "COMPOSE_REMOVE_ORPHANS": "1",
        },
        capture_output=True,
        encoding="utf8",
        timeout=15,
    )
    assert "sample" not in result.stdout + result.stderr
    assert result.returncode == expected, (result.stderr, calls.read_text())
    assert ("健康检查通过" in result.stdout) == (expected == 0)
    assert ("API 已就绪" in result.stdout) == (api and expected == 0)
    if expected == 130:
        assert "reason=interrupted" in result.stderr
    for path in (".env", ".env.postgres"):
        assert (workspace / path).read_text() == "sample-local"
    return calls.read_text().splitlines()


@pytest.mark.parametrize(
    "case",
    [
        "volume",
        "network",
        "other",
        "mount",
        "shared",
        "endpoint",
        "binding",
        "name",
        "duplicate",
        "detached",
        "network_changed",
        "project.working_dir",
        "project.config_files",
        "oneoff",
        "config-hash",
        "remote",
        "port",
    ],
)
def test_conflict_before_mutation(workspace, case):
    state = workspace / "state.json"
    initial = '{"postgres": "running"}'
    state.write_text(initial)
    calls = run(workspace, case, 8)
    assert all(c.startswith(("context", "config", "inventory")) for c in calls)
    assert state.read_text() == initial


@pytest.mark.parametrize(
    ("case", "code"),
    [
        ("ls_error", 6),
        ("inspect_error", 6),
        ("race", 8),
        ("lost", 8),
        ("replaced", 8),
        ("layer", 5),
        ("late", 8),
        ("failed", 5),
    ],
)
def test_query_or_start_failure_stops_without_cleanup(workspace, case, code):
    calls = run(workspace, case, code, api=True)
    assert not any(c.startswith(("build", "ps")) for c in calls)
    if case in ("ls_error", "inspect_error", "race", "lost", "replaced", "layer"):
        assert not any(c.startswith(("up", "start")) for c in calls)
    else:
        assert calls[-1] == "start postgres"
        assert json.loads((workspace / "state.json").read_text()) == {
            "postgres": "created",
            "redis": "created",
        }


@pytest.mark.parametrize(
    ("case", "last", "resume"),
    [
        ("create", "up ", ["start postgres", "start redis"]),
        ("start", "start postgres", ["start redis"]),
        ("wait", "ps ", []),
        ("child", "ps ", []),
        ("probe", "probe", []),
    ],
)
def test_interrupt_then_retry(workspace, case, last, resume):
    api = case == "probe"
    calls = run(workspace, case, 130, api=api)
    assert calls[-1].startswith(last)
    again = run(workspace, "retry", 0, api=api)
    assert again[:4] == ["context", "config --format json", "config --hash=*", "inventory"]
    assert [c for c in again if c.startswith("start ")] == resume
    assert not any(c.startswith("build") for c in again)
    if case == "create":
        assert "pull --policy missing redis" in again
        assert "up --no-start --no-build --pull never --no-recreate redis" in again
    else:
        assert not any(c.startswith(("pull", "up")) for c in again)
    assert sum(c.startswith("ps ") for c in again) == (4 if api else 2)


def test_concurrent_start_rejected_before_running_anything(workspace):
    calls = run(workspace, "concurrent", 8)
    assert calls[-1] == "inventory"
    assert not any(c.startswith(("start", "ps")) for c in calls)


def test_only_restart_stopped_dependency_keep_backend(workspace):
    state = workspace / "state.json"
    state.write_text(json.dumps({"backend": "running", "postgres": "exited", "redis": "running"}))
    calls = run(workspace, "retry", 0)
    assert [c for c in calls if c.startswith(("start", "up", "pull", "build"))] == [
        "start postgres"
    ]
    assert "probe" not in calls and set(json.loads(state.read_text()).values()) == {"running"}


def test_compose_requires_workspace_marker():
    config = (ROOT / "deploy/docker-compose.yml").read_text(encoding="utf8")
    assert "io.secdata.workspace: ${SDH_WORKSPACE:?" in config
    for name in ("postgres", "redis", "backend", "default", "postgres-data", "redis-data"):
        assert f"  {name}:\n    labels: *workspace" in config
