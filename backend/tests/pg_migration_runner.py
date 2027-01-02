"""在父进程校验一次性库登记，迁移子进程仅接收迁移身份。"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import URL

from tests.pg_identity import IdentityError
from tests.pg_sandbox import _Allocation


def registered_password(owner: _Allocation, *, case: str = "mode_c") -> str:
    owner._check_record("created")
    db = owner.sandbox
    if (
        case
        not in {
            "mode_c",
            "mode_b_audit",
            "mode_b_seed",
            "mode_b_admin",
            "mode_b_login",
            "mode_b_scope",
        }
        or owner.created["case"] != case
        or owner.created["port"] != db.port
        or owner.created["cluster"] != db.target.cluster_name
        or owner.created["target"] != db.target.model_dump()
        or not owner.migration_password
    ):
        raise IdentityError("migration_registration")
    return owner.migration_password


def migrate(owner, expected, action, revision, *, error=None, case="mode_c"):
    # 应用测试只能从本次空库升到指定修订，禁止借此执行降级或故障注入。
    if case in {"mode_b_audit", "mode_b_seed", "mode_b_admin", "mode_b_login", "mode_b_scope"} and (
        expected,
        action,
        revision,
        error,
    ) != (
        "empty",
        "upgrade",
        "0007",
        None,
    ):
        raise IdentityError("audit_migration")
    secret = registered_password(owner, case=case)
    db = owner.sandbox
    target = db.target.model_dump()
    if error == "database_ok":
        # 只改子进程预期 OID，连接仍指向本轮独占的库。
        target["database_oid"] += 1
    url = URL.create(
        "postgresql+asyncpg", "qa_migrate", secret, "127.0.0.1", db.port, db.target.database
    )
    keep = {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "PATH", "COMSPEC", "LANG"}
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
    env["MIGRATION_DATABASE_URL"] = url.render_as_string(hide_password=False)
    request = dict(
        target=target,
        expected=expected,
        action=action,
        revision=revision,
        interrupt=error == "ddl_interrupted",
    )
    result = subprocess.run(
        [sys.executable, "-B", "-m", "tests.pg_migration"],
        input=json.dumps(request).encode(),
        env=env,
        capture_output=True,
        timeout=30,
    )
    # 不在断言中展开整个子进程结果，避免意外暴露连接串。
    if secret.encode() in result.stdout + result.stderr:
        pytest.fail("迁移输出包含凭证", pytrace=False)
    if error:
        assert result.returncode == 1
        assert result.stderr.strip().endswith(b"[migrate] online_migration_failed")
        assert result.stdout.strip() == error.encode()
    else:
        assert result.returncode == 0
        assert result.stdout.strip() == b"migrated"
