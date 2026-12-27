"""TC-DEV-001/002。只运行临时工作区里的脚本，禁止调用实际 Docker。"""

import subprocess
from pathlib import Path

import pytest

from tests.dev_process import bash_path, process_env

pytestmark = pytest.mark.unit
SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"

_BASH = """
docker() { echo forbidden >> calls; return 99; }
if [[ "$CASE" == missing ]]; then
  unset -f docker
  dirname() { echo scripts; }
  PATH="$PWD"
elif [[ "$CASE" == workspace ]]; then
  cd() { echo sample-path >&2; return 42; }
elif [[ "$CASE" == cdpath ]]; then
  CDPATH="$PWD/other"
fi
source scripts/dev.sh
"""


def run_script(tmp_path, case, *args):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    if case == "cdpath":
        (tmp_path / "other" / "scripts").mkdir(parents=True)
    for source, target in (("dev.sh", "dev.sh"), ("check_dev_tools.py", "real_tools.py")):
        (scripts / target).write_bytes((SCRIPTS / source).read_bytes())
    stub = Path(__file__).resolve().parents[1] / "dev_docker_stub.py"
    (scripts / "check_dev_tools.py").write_bytes(stub.read_bytes())
    env = {
        **process_env(),
        "CASE": case,
        "DOCKER_CONTEXT": "sample-context",
        "COMPOSE_FILE": "sample-override",
        "SDH_PROBE_IMAGE": "sample-override",
    }
    result = subprocess.run(
        [bash_path(), "-c", _BASH, "scripts/dev.sh", *args],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        encoding="utf8",
        timeout=15,
    )
    assert not result.stdout
    assert "sample" not in result.stderr and "Traceback" not in result.stderr
    assert not list(tmp_path.glob(".env*"))
    directory = tmp_path / "directory"
    if directory.exists():
        assert not Path(directory.read_text(encoding="utf8")).exists()
    calls = tmp_path / "calls"
    return result, calls.read_text().splitlines() if calls.exists() else []


@pytest.mark.parametrize(
    "args",
    [
        ("--sample",),
        ("",),
        ("--with-api", "--with-api"),
        ("--with-api", "sample"),
        ("sample", "--with-api"),
    ],
)
def test_invalid_args_stop_before_tools(tmp_path, args):
    result, calls = run_script(tmp_path, "invalid", *args)
    assert result.returncode == 2 and not calls
    assert "reason=invalid_arguments" in result.stderr
    assert "./scripts/dev.sh 或 ./scripts/dev.sh --with-api" in result.stderr


@pytest.mark.parametrize(
    ("case", "code", "reason", "count"),
    [
        ("workspace", 1, "stage=workspace reason=internal_error status=42", 0),
        ("internal", 1, "stage=tools reason=internal_error", 1),
        ("missing", 3, "docker_missing", 0),
        ("lost_cli", 3, "docker_unavailable", 1),
        ("daemon", 3, "daemon_unavailable status=19", 1),
        ("timeout", 3, "daemon_unavailable status=timeout", 1),
        ("empty", 3, "daemon_unavailable status=invalid", 1),
        ("plugin", 3, "compose_unavailable status=19", 2),
        ("quiet", 3, "compose_capability status=19", 3),
        ("json", 3, "compose_capability status=19", 4),
        ("bad_json", 3, "compose_capability status=invalid", 4),
        ("bad_shape", 3, "compose_capability status=invalid", 4),
        ("wrong_image", 3, "compose_capability status=invalid", 4),
        ("hash", 3, "compose_capability status=19", 5),
        ("ps", 3, "compose_capability status=19", 6),
        ("bad_ps", 3, "compose_capability status=invalid", 6),
    ],
)
def test_preflight_stops_at_first_failure(tmp_path, case, code, reason, count):
    result, calls = run_script(tmp_path, case)
    assert result.returncode == code and reason in result.stderr
    assert calls == ["daemon", "plugin", "quiet", "json", "hash", "ps"][:count]


@pytest.mark.parametrize(
    ("case", "args"), [("valid", ()), ("empty_ps", ("--with-api",)), ("cdpath", ())]
)
def test_supported_tools_reach_missing_config(tmp_path, case, args):
    result, calls = run_script(tmp_path, case, *args)
    assert result.returncode == 4 and "配置缺失" in result.stderr
    assert calls == ["daemon", "plugin", "quiet", "json", "hash", "ps"]
