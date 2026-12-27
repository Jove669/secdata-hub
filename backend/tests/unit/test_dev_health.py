"""TC-DEV-004～008。运行真实 Bash 入口和分阶段启动逻辑，不连接 Docker。"""

import io
import json
import runpy
import subprocess
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.api import health
from tests.dev_process import bash_path, install_startup, process_env

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[3]
_BASH = """
docker() { echo forbidden >> calls; return 99; }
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
API = row("backend", ID="b" * 64)
STARTING = row("redis", Health="starting")
READY = json.dumps([PG, REDIS])
ALL = {"output": json.dumps([PG, REDIS, API])}
OK = {"ok": True, "detail": "ok"}
DOWN = {"ok": False, "detail": "unavailable"}
BODY = {"status": "ready", "dependencies": {"postgres": OK, "redis": OK}}
SUCCESS = {"http": 200, "body": json.dumps(BODY)}
BUSY = {
    "http": 503,
    "body": json.dumps({"status": "not_ready", "dependencies": {"postgres": DOWN, "redis": OK}}),
}
UP = "up --no-start --no-build --pull never --no-recreate"
PREPARE = ["config --format json", "pull --policy missing postgres redis", f"{UP} postgres redis"]
API_PREPARE = [
    *PREPARE,
    "ps postgres redis",
    "ps postgres redis",
    "build backend",
    f"{UP} --no-deps backend",
]


def run_health(
    tmp_path,
    steps,
    *,
    api=False,
    code=6,
    reason="",
    events=None,
    commands=None,
    stage="health",
    prefix=None,
):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "dev.sh").write_bytes((ROOT / "scripts/dev.sh").read_bytes())
    # 前置分支已有独立测试，命令替身在 Python 入口之后才生效。
    (scripts / "check_dev_tools.py").write_text("raise SystemExit(0)", encoding="utf8")
    (scripts / "check_dev_config.py").write_text("def check_delivery(s): pass", encoding="utf8")
    install_startup(scripts)
    for name in (".env", ".env.postgres"):
        (tmp_path / name).write_text("sample-local", encoding="utf8")
    if api and prefix is None:
        steps = [{"output": READY}, {"output": READY}, *steps]
    plan = {"steps": steps, "commands": commands or {}}
    (tmp_path / "steps.json").write_text(json.dumps(plan), encoding="utf8")
    args = ["--with-api"] if api else []
    result = subprocess.run(
        [bash_path(), "-c", _BASH, "scripts/dev.sh", *args],
        cwd=tmp_path,
        env={**process_env(), "COMPOSE_REMOVE_ORPHANS": "1"},
        capture_output=True,
        encoding="utf8",
        timeout=15,
    )
    assert "sample" not in result.stdout + result.stderr
    assert result.returncode == code, result.stderr
    services = "postgres redis backend" if api else "postgres redis"
    if code:
        assert f"stage={stage}" in result.stderr and f"reason={reason}" in result.stderr
        assert "健康检查通过" not in result.stdout and "下一步" not in result.stdout
        assert "API 已就绪" not in result.stdout + result.stderr
    else:
        assert not result.stderr and f"容器健康检查通过: {services}" in result.stdout
        assert ("API 已就绪" in result.stdout) == api
    expected = list(prefix if prefix is not None else API_PREPARE if api else PREPARE)
    expected.extend(
        f"ps {services}" if event == "ps" else event
        for event in (["ps"] if events is None else events)
    )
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
    # 即使容器全部健康，只有存活探针的响应也不能报告 API 就绪。
    live = {"http": 200, "body": '{"status":"ok","service":"backend"}'}
    run_health(tmp_path, [ALL, live], api=True, reason="invalid_response", events=["ps", "probe"])


def test_api_ready_after_two_healthy_queries(tmp_path):
    output = json.dumps([API, PG, REDIS])
    run_health(
        tmp_path,
        [{"output": output}, SUCCESS, {"output": output}],
        api=True,
        code=0,
        events=["ps", "probe", "ps"],
    )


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


@pytest.mark.parametrize(
    "first",
    [
        BUSY,
        {"http": 200, "refused": True},
        {**SUCCESS, "slow": True},
        {"output": "ready", "timeout": True, "elapsed": 3},
    ],
)
def test_temporary_probe_failure_requires_fresh_snapshot(tmp_path, first):
    run_health(
        tmp_path,
        [ALL, first, ALL, SUCCESS, ALL],
        api=True,
        code=0,
        events=["ps", "probe", "sleep 2", "ps", "probe", "ps"],
    )


@pytest.mark.parametrize(
    "response",
    [
        {**SUCCESS, "http": 302},
        {**SUCCESS, "http": 500},
        {**SUCCESS, "http": 503},
        {**BUSY, "http": 200},
        {**SUCCESS, "mime": "text/html"},
        {**SUCCESS, "headers": {"Content-Type": "text/html"}},
        {**SUCCESS, "headers": {"Content-Length": "1"}},
        {**SUCCESS, "headers": {"Transfer-Encoding": "chunked"}},
        {**SUCCESS, "length": "sample-invalid"},
        {**SUCCESS, "length": "42"},
        {**SUCCESS, "left": 3},
        {"http": 200, "body": "sample-invalid"},
        {"http": 200, "body": SUCCESS["body"] + " " * 4096},
        {"http": 200, "body": '{"status":"sample-duplicate",' + SUCCESS["body"][1:]},
        {"http": 200, "body": SUCCESS["body"].replace("true", "1")},
        {"http": 200, "body": SUCCESS["body"].replace('"detail": "ok"', '"detail": "sample"')},
        {"http": 200, "body": json.dumps({**BODY, "extra": "sample-extra"})},
        {"http": 200, "body": json.dumps({**BODY, "dependencies": {"postgres": OK}})},
        {"http": 503, "body": json.dumps({**BODY, "status": "not_ready"})},
        {"http": 503, "body": "sample-invalid"},
        {"output": "sample-untrusted"},
    ],
)
def test_probe_contract_failure_is_terminal(tmp_path, response):
    run_health(
        tmp_path, [ALL, response], api=True, reason="invalid_response", events=["ps", "probe"]
    )


def test_exec_error_does_not_accept_partial_success(tmp_path):
    run_health(
        tmp_path,
        [ALL, {"output": "ready", "error": True}],
        api=True,
        reason="probe_failed status=18",
        events=["ps", "probe"],
    )


def test_api_phase_never_probes_an_unverified_container(tmp_path):
    output = json.dumps([PG, REDIS, row("backend", ID="--sample-option")])
    run_health(tmp_path, [{"output": output}], api=True, reason="invalid_id")


def test_dependencies_cannot_change_between_phases(tmp_path):
    output = json.dumps([row("postgres", ID="sample-replaced"), REDIS, API])
    run_health(tmp_path, [{"output": output}], api=True, reason="container_changed")


def test_api_success_invalidated_by_dependency_regression(tmp_path):
    last = {"output": json.dumps([PG, row("redis", Health="unhealthy"), API])}
    run_health(
        tmp_path, [ALL, SUCCESS, last], api=True, reason="not_healthy", events=["ps", "probe", "ps"]
    )


def test_wait_for_backend_health_before_probe(tmp_path):
    first = {"output": json.dumps([PG, REDIS, {**API, "Health": "starting"}])}
    run_health(
        tmp_path,
        [first, ALL, SUCCESS, ALL],
        api=True,
        code=0,
        events=["ps", "sleep 2", "ps", "probe", "ps"],
    )


@pytest.mark.parametrize(
    ("name", "stage", "prefix"),
    [
        ("pull:redis", "image", PREPARE[:2]),
        ("up:redis", "start", PREPARE),
        ("build:backend", "image", API_PREPARE[:-1]),
        ("up:backend", "start", API_PREPARE),
    ],
)
@pytest.mark.parametrize("timeout", [True, False])
def test_image_and_start_stop_at_failed_command(tmp_path, name, stage, prefix, timeout):
    steps = [{"output": READY}] * 2 if "backend" in name else []
    run_health(
        tmp_path,
        steps,
        api=True,
        prefix=prefix,
        stage=stage,
        events=[],
        commands={name: {"timeout": timeout, "error": not timeout}},
        code=7 if timeout else 5,
        reason="timeout" if timeout else "command_failed status=18",
    )


def test_dependency_failure_never_starts_backend(tmp_path):
    run_health(
        tmp_path,
        [{"output": "[]"}],
        api=True,
        prefix=PREPARE,
        events=["ps postgres redis"],
        reason="missing_service",
    )


def test_image_time_excluded_and_stage_deadlines_independent(tmp_path):
    commands = {
        "pull:redis": {"elapsed": 599},
        "up:redis": {"elapsed": 89},
        "build:backend": {"elapsed": 590},
        "up:backend": {"elapsed": 88},
    }
    # 上一阶段只剩一秒。API 仍获得独立预算，单次探测最多使用剩下的两秒。
    run_health(
        tmp_path,
        [ALL, {**SUCCESS, "elapsed": 1.5}, ALL],
        api=True,
        code=0,
        commands=commands,
        events=["ps", "probe", "ps"],
    )


def test_start_time_counts_toward_health_wait(tmp_path):
    run_health(
        tmp_path,
        [{"output": READY, "elapsed": 1}],
        code=7,
        reason="timeout",
        commands={"up:redis": {"elapsed": 89}},
    )


def test_api_query_timeout_is_not_a_retryable_probe(tmp_path):
    run_health(tmp_path, [{**ALL, "timeout": True}], api=True, code=7, reason="timeout")


def test_continuous_503_has_one_deadline(tmp_path):
    run_health(
        tmp_path,
        [ALL, BUSY] * 45,
        api=True,
        code=7,
        reason="timeout",
        events=["ps", "probe", "sleep 2"] * 45,
    )


def test_probe_cannot_claim_success_after_deadline(tmp_path):
    run_health(
        tmp_path,
        [ALL, {**SUCCESS, "elapsed": 0.5}],
        api=True,
        code=7,
        commands={"up:backend": {"elapsed": 89.5}},
        reason="timeout",
        events=["ps", "probe"],
    )


def test_final_check_counts_toward_api_deadline(tmp_path):
    run_health(
        tmp_path,
        [ALL, SUCCESS, {**ALL, "elapsed": 90}],
        api=True,
        code=7,
        reason="timeout",
        events=["ps", "probe", "ps"],
    )


@pytest.mark.parametrize("available", [True, False])
async def test_real_readyz_response_matches_container_probe(client, monkeypatch, available):
    # 直接使用 FastAPI 在进程内生成的状态、响应头和正文，避免两端只与各自的示例自洽。
    monkeypatch.setattr(health, "check_database", AsyncMock(return_value=(available, "")))
    monkeypatch.setattr(health, "check_redis", AsyncMock(return_value=(True, "")))
    response = await client.get("/readyz")
    assert response.status_code == (200 if available else 503)
    wire = f"HTTP/1.1 {response.status_code} {response.reason_phrase}\r\n".encode()
    wire += b"".join(k + b": " + v + b"\r\n" for k, v in response.headers.raw)
    wire += b"\r\n" + response.content
    # 仅替换底层套接字，保留 http.client 的真实请求构造、响应头和长度解析。
    local = MagicMock()
    local.makefile.return_value = io.BytesIO(wire)
    probe = runpy.run_path(str(ROOT / "scripts/probe_dev_ready.py"))["probe"]
    with patch("socket.create_connection", return_value=local) as connect:
        result = probe()
    assert connect.call_args.args[0] == ("127.0.0.1", 8000)
    assert local.sendall.call_args.args[0].startswith(b"GET /readyz HTTP/1.1\r\n")
    assert result == ("ready" if available else "retry")


def test_launcher_cannot_skip_preflight(tmp_path):
    # 用独立空目录执行，模块直接运行必须停止，不能绕过 Bash 入口。
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/start_dev.py")],
        cwd=tmp_path,
        env=process_env(),
        capture_output=True,
        encoding="utf8",
        timeout=10,
    )
    assert result.returncode == 1 and not result.stdout
    assert result.stderr == "请从 scripts/dev.sh 启动\n"
    assert not list(tmp_path.iterdir())
