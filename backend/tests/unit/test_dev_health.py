"""TC-DEV-005/006。运行真实 Bash 入口和健康检查，不连接 Docker。"""

import json
import subprocess
from pathlib import Path

import pytest

from tests.dev_process import bash_path, process_env

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[3]
_BASH = """
docker() {
    [[ "$1 $2 $3 $4 $5" == "compose --env-file .env --env-file .env.postgres" ]] || exit 98
    [[ "$6 $7" == "-f deploy/docker-compose.yml" ]] || exit 98
    echo "${*:8}" >> calls
    echo "sample-docker-error" >&2
    case "$8" in
        config) echo '{}';;
        up) return 0;;
        *) exit 99;;
    esac
}
source scripts/dev.sh
"""


def row(service, **overrides):
    return {
        "Project": "secdata-hub",
        "Service": service,
        "Name": f"secdata-{service}",
        "ID": f"sample-{service}",
        "State": "running",
        "Health": "healthy",
        "Labels": "sample-private",
        **overrides,
    }


PG = row("postgres")
REDIS = row("redis")
API = row("backend")
STARTING = row("redis", Health="starting")
READY = json.dumps([PG, REDIS])


def run_health(tmp_path, steps, *, api=False, code=6, reason="", events=None):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    for source, target in (("dev.sh", "dev.sh"), ("check_dev_health.py", "real_health.py")):
        (scripts / target).write_bytes((ROOT / "scripts" / source).read_bytes())
    # 前置分支已有独立测试。Bash 函数只拦截 config 和 up，Python 的 ps 单独拦截。
    (scripts / "check_dev_tools.py").write_text("raise SystemExit(0)", encoding="utf8")
    (scripts / "check_dev_config.py").write_text("import sys\nsys.stdin.read()", encoding="utf8")
    stub = ROOT / "backend/tests/dev_health_stub.py"
    (scripts / "check_dev_health.py").write_bytes(stub.read_bytes())
    for name in (".env", ".env.postgres"):
        (tmp_path / name).write_text("sample-local", encoding="utf8")
    (tmp_path / "steps.json").write_text(json.dumps(steps), encoding="utf8")
    args = ["--with-api"] if api else []
    result = subprocess.run(
        [bash_path(), "-c", _BASH, "scripts/dev.sh", *args],
        cwd=tmp_path,
        env=process_env(),
        capture_output=True,
        encoding="utf8",
        timeout=15,
    )
    assert "sample" not in result.stdout + result.stderr
    assert result.returncode == code, result.stderr
    services = "postgres redis backend" if api else "postgres redis"
    if code:
        assert "stage=health" in result.stderr and f"reason={reason}" in result.stderr
        assert "健康检查通过" not in result.stdout and "下一步" not in result.stdout
    else:
        assert not result.stderr and f"容器健康检查通过: {services}" in result.stdout
        assert "API 已就绪" not in result.stdout
    expected = ["config --format json", f"up -d {services}"]
    expected.extend(f"ps {services}" if event == "ps" else event for event in (events or ["ps"]))
    assert (tmp_path / "calls").read_text(encoding="utf8").splitlines() == expected
    for name in (".env", ".env.postgres"):
        assert (tmp_path / name).read_text(encoding="utf8") == "sample-local"


@pytest.mark.parametrize(
    ("output", "reason"),
    [
        ("", "missing_service"),
        ("[]", "missing_service"),
        ("sample-invalid", "invalid_json"),
        (json.dumps([PG, row("redis", Extra=float("nan"))]), "invalid_json"),
        (json.dumps(PG) + "\n" + json.dumps(row("redis", Extra=float("inf"))), "invalid_json"),
        (READY + " sample-tail", "invalid_json"),
        ("[null]", "invalid_row"),
        ('{"Service":"redis","Health":"unhealthy","Health":"healthy"}', "duplicate_field"),
        (json.dumps([PG]), "missing_service"),
        (json.dumps([API]), "missing_service"),
        (json.dumps([PG, PG, REDIS]), "duplicate_service"),
        (json.dumps([PG, row("redis", ID=PG["ID"])]), "invalid_id"),
        (json.dumps([PG, row("redis", ID="")]), "invalid_id"),
        (json.dumps([PG, row("redis", Project="sample-foreign")]), "wrong_target"),
        (json.dumps([PG, row("redis", Name="sample-foreign")]), "wrong_target"),
        (json.dumps([PG, {k: v for k, v in REDIS.items() if k != "Health"}]), "not_healthy"),
        (json.dumps([PG, row("redis", Health="unhealthy")]), "not_healthy"),
        (json.dumps([PG, row("redis", Health="healthy ")]), "not_healthy"),
        (json.dumps([PG, row("redis", Health=None)]), "not_healthy"),
        (json.dumps([STARTING, row("postgres", State="dead")]), "not_running"),
        (json.dumps([STARTING]), "missing_service"),
    ],
)
def test_invalid_snapshot_stops_immediately(tmp_path, output, reason):
    run_health(tmp_path, [{"output": output}], reason=reason)


@pytest.mark.parametrize("state", ["exited", "dead", "restarting", "paused", "created", None])
def test_non_running_with_stale_health_fails(tmp_path, state):
    output = json.dumps([row("postgres", State=state), REDIS])
    run_health(tmp_path, [{"output": output}], reason="not_running")


@pytest.mark.parametrize("output", [json.dumps(PG), READY])
def test_nonzero_query_discards_output(tmp_path, output):
    run_health(tmp_path, [{"output": output, "error": True}], reason="query_failed status=18")


def test_starting_then_healthy_with_unrelated_backend(tmp_path):
    # 两种 Compose 输出均需支持，顺序无关。默认模式不因额外 backend 异常而失败。
    lines = "\n".join(map(json.dumps, [REDIS, PG, row("backend", State="dead")]))
    steps = [{"output": json.dumps([PG, STARTING])}, {"output": lines}, {"output": READY}]
    run_health(tmp_path, steps, code=0, events=["ps", "sleep 2", "ps", "ps"])


def test_api_mode_requires_backend_container(tmp_path):
    run_health(tmp_path, [{"output": READY}], api=True, reason="missing_service")


def test_api_container_health_has_no_readiness_claim(tmp_path):
    output = json.dumps([API, PG, REDIS])
    run_health(tmp_path, [{"output": output}] * 2, api=True, code=0, events=["ps", "ps"])


@pytest.mark.parametrize(
    ("last", "reason"),
    [
        ({"output": json.dumps([PG, STARTING])}, "recheck_failed"),
        ({"output": json.dumps([PG, row("redis", Health="unhealthy")])}, "not_healthy"),
        ({"output": json.dumps([PG, row("redis", ID="sample-other")])}, "container_changed"),
        ({"output": READY, "error": True}, "query_failed status=18"),
    ],
)
def test_last_query_can_invalidate_success(tmp_path, last, reason):
    run_health(tmp_path, [{"output": READY}, last], reason=reason, events=["ps", "ps"])


@pytest.mark.parametrize(
    ("steps", "events"),
    [
        ([{"output": READY, "timeout": True}], ["ps"]),
        ([{"output": json.dumps([PG, STARTING]), "elapsed": 89.5}], ["ps", "sleep 0.5"]),
        ([{"output": READY}, {"output": READY, "elapsed": 90}], ["ps", "ps"]),
    ],
)
def test_health_deadline_cannot_fall_through(tmp_path, steps, events):
    run_health(tmp_path, steps, code=7, reason="timeout", events=events)
