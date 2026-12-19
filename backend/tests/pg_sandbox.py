"""数据库集成测试的一次性实例。只接收本机二进制目录，不接受已有实例或数据目录。"""

import asyncio
import json
import os
import secrets
import shutil
import socket
import subprocess
import tempfile
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import asyncpg
from sqlalchemy import URL

from tests.pg_identity import DatabaseIdentity, IdentityError, verify_identity

_CLIENTS = (
    "qa_app",
    "qa_probe",
    "qa_direct",
    "qa_inherit",
    "qa_switch",
    "qa_default",
    "qa_temp",
    "qa_schema",
    "qa_cross",
)


@dataclass(frozen=True)
class Sandbox:
    target: DatabaseIdentity
    control: DatabaseIdentity | None
    port: int
    passwords: dict[str, str] = field(repr=False)

    def url(self, role: str) -> URL:
        target = self.control if role == "qa_other" else self.target
        if target is None:
            raise IdentityError("missing_control")
        return URL.create(
            "postgresql+asyncpg",
            role,
            self.passwords[role],
            "127.0.0.1",
            self.port,
            target.database,
        )


@asynccontextmanager
async def _session(
    port: int, database: str, role: str, passwords: dict[str, str], cluster: str
) -> AsyncIterator[asyncpg.Connection]:
    conn = await asyncpg.connect(
        host="127.0.0.1",
        port=port,
        database=database,
        user=role,
        password=passwords[role],
        ssl=False,
        timeout=5,
        command_timeout=5,
    )
    try:
        async with conn.transaction(readonly=True):
            ok = await conn.fetchval(
                """SELECT current_setting('cluster_name') = $1 AND current_database() = $2
                   AND current_user = $3 AND session_user = $3""",
                cluster,
                database,
                role,
            )
        if not ok:
            raise IdentityError("bootstrap_target")
        yield conn
    finally:
        await conn.close(timeout=5)


async def _identity(conn, cluster: str, name: str, owner: str) -> DatabaseIdentity:
    async with conn.transaction(readonly=True):
        oid = await conn.fetchval(
            "SELECT oid FROM pg_database WHERE datname = $1 AND datdba = $2::regrole::oid",
            name,
            owner,
        )
    if oid is None:
        raise IdentityError("database_owner")
    return DatabaseIdentity(
        cluster_name=cluster,
        database=name,
        database_oid=oid,
        database_owner=owner,
        schema_name="public",
    )


async def _prepare(port: int, cluster: str, passwords: dict[str, str], *, check_roles: bool):
    control = None
    async with _session(port, "postgres", "qa_init", passwords, cluster) as admin:
        # 角色名来自固定列表，口令由本地随机十六进制生成。禁止从外部传入 SQL。
        for role, secret in passwords.items():
            if role != "qa_init":
                await admin.execute(f"CREATE ROLE {role} LOGIN PASSWORD '{secret}'")
        await admin.execute("""
            REVOKE ALL ON DATABASE postgres, template1 FROM PUBLIC;
            GRANT CONNECT ON DATABASE postgres TO qa_manager;
            ALTER ROLE qa_manager CREATEDB;
        """)
        if check_roles:
            await admin.execute("""
                GRANT CONNECT ON DATABASE postgres TO qa_cross;
                ALTER ROLE qa_direct CREATEDB;
                GRANT qa_migrate TO qa_inherit WITH INHERIT TRUE, SET FALSE;
                GRANT qa_migrate TO qa_switch WITH INHERIT FALSE, SET TRUE;
            """)
        maintenance = await _identity(admin, cluster, "postgres", "qa_init")
        if check_roles:
            await admin.execute(
                "CREATE DATABASE qa_control OWNER qa_manager ALLOW_CONNECTIONS false"
            )
            control = await _identity(admin, cluster, "qa_control", "qa_manager")
            await admin.execute("REVOKE ALL ON DATABASE qa_control FROM PUBLIC")
            await admin.execute("ALTER DATABASE qa_control OWNER TO qa_init")
            await admin.execute("ALTER DATABASE qa_control ALLOW_CONNECTIONS true")
    if control is not None:
        async with _session(port, "qa_control", "qa_init", passwords, cluster) as admin:
            await admin.execute("""
                CREATE TABLE sentinel (marker integer, revision text);
                INSERT INTO sentinel VALUES (7, 'baseline');
                GRANT SELECT ON sentinel TO qa_other;
                GRANT CONNECT ON DATABASE qa_control TO qa_other;
            """)
    async with _session(port, "postgres", "qa_manager", passwords, cluster) as manager:
        await verify_identity(manager, maintenance, "qa_manager", "manager")
        await manager.execute("CREATE DATABASE qa_run ALLOW_CONNECTIONS false")
        target = await _identity(manager, cluster, "qa_run", "qa_manager")
        await manager.execute("REVOKE ALL ON DATABASE qa_run FROM PUBLIC")
        await manager.execute("ALTER DATABASE qa_run ALLOW_CONNECTIONS true")
    async with _session(port, "qa_run", "qa_manager", passwords, cluster) as owner:
        await verify_identity(owner, target, "qa_manager", "manager")
        await owner.execute("GRANT CREATE ON SCHEMA public TO qa_migrate")
        if check_roles:
            await owner.execute("GRANT CREATE ON SCHEMA public TO qa_schema")
            await owner.execute("GRANT TEMP ON DATABASE qa_run TO qa_temp")
        clients = _CLIENTS if check_roles else ("qa_app",)
        await owner.execute("GRANT CONNECT ON DATABASE qa_run TO qa_migrate," + ",".join(clients))
    async with _session(port, "qa_run", "qa_migrate", passwords, cluster) as migration:
        await verify_identity(migration, target, "qa_migrate", "migration")
        await migration.execute("""
            CREATE TABLE sample (marker integer PRIMARY KEY);
            GRANT SELECT, INSERT ON sample TO qa_app;
        """)
        if check_roles:
            await migration.execute("ALTER DEFAULT PRIVILEGES GRANT INSERT ON TABLES TO qa_default")
        else:
            await migration.execute("INSERT INTO sample VALUES (0)")
    roles = (*clients, "qa_other") if check_roles else clients
    return maintenance, Sandbox(target, control, port, {role: passwords[role] for role in roles})


async def confirm_ownership(conn: asyncpg.Connection, target: DatabaseIdentity) -> None:
    """在已核实的实例上复查建库登记，名字相同仍须匹配所有者和 OID。"""
    actual = await _identity(conn, target.cluster_name, target.database, "qa_manager")
    if actual != target:
        raise IdentityError("cleanup_ownership")


async def _release(maintenance: DatabaseIdentity, sandbox: Sandbox, password: str) -> None:
    cluster = maintenance.cluster_name
    async with _session(
        sandbox.port, "postgres", "qa_manager", {"qa_manager": password}, cluster
    ) as manager:
        await verify_identity(manager, maintenance, "qa_manager", "manager")
        if sandbox.target.database != "qa_run" or sandbox.target.cluster_name != cluster:
            raise IdentityError("cleanup_ownership")
        await confirm_ownership(manager, sandbox.target)
        await manager.execute("DROP DATABASE qa_run")
        if await manager.fetchval("SELECT EXISTS (SELECT FROM pg_database WHERE datname='qa_run')"):
            raise IdentityError("cleanup_incomplete")


@contextmanager
def isolated_postgres(
    bin_dir: Path, *, case: Literal["TC-DB-002", "mode_a", "mode_b"]
) -> Iterator[Sandbox]:
    """同步夹具在事件循环外启停服务。异常时保留未确认回收的独立目录。"""
    exe = ".exe" if os.name == "nt" else ""
    initdb = bin_dir / f"initdb{exe}"
    ctl = bin_dir / f"pg_ctl{exe}"
    keep = {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "PATH", "COMSPEC", "LANG", "HOME"}
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}

    def run(*args):
        # Windows 子服务会继承管道句柄，启动时捕获输出将一直等到服务退出。
        process = subprocess.run(
            args,
            stdin=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdout=subprocess.PIPE if "--version" in args else subprocess.DEVNULL,
            env=env,
            timeout=45,
            check=False,
        )
        if process.returncode:
            raise RuntimeError(f"{Path(args[0]).stem} 执行失败，退出码 {process.returncode}")
        return process.stdout

    if not all(
        b" 16." in run(tool, "--version") for tool in (initdb, ctl, bin_dir / f"postgres{exe}")
    ):
        raise ValueError("需要 PostgreSQL 16")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    check_roles = case == "TC-DB-002"
    prefix = {"TC-DB-002": "tc002_", "mode_a": "mode_a_", "mode_b": "mode_b_"}[case]
    cluster = prefix + secrets.token_hex(12)
    root = Path(tempfile.mkdtemp(prefix=cluster + "_"))
    data = root / "data"
    record = root / "allocation.json"
    clients = (*_CLIENTS, "qa_other") if check_roles else ("qa_app",)
    passwords = {
        role: secrets.token_hex(24) for role in ("qa_init", "qa_manager", "qa_migrate", *clients)
    }
    pwfile = root / "bootstrap"
    try:
        pwfile.write_text(passwords["qa_init"] + "\n", encoding="ascii")
        run(
            initdb,
            "-D",
            data,
            "-U",
            "qa_init",
            "--encoding=UTF8",
            "--locale=C",
            "--auth=scram-sha-256",
            f"--pwfile={pwfile}",
        )
    finally:
        pwfile.unlink(missing_ok=True)
    with (data / "postgresql.conf").open("a", encoding="utf-8") as config:
        config.write(
            f"\ncluster_name='{cluster}'\nlisten_addresses='127.0.0.1'\nport={port}\n"
            "unix_socket_directories=''\nlog_min_error_statement=panic\nlog_statement=none\n"
        )

    def register(state: str, target: DatabaseIdentity | None = None):
        entry = {
            "cluster": cluster,
            "case": case,
            "pid": os.getpid(),
            "port": port,
            "state": state,
            "target": target.model_dump() if target else None,
        }
        record.write_text(json.dumps(entry), encoding="utf-8")
        return entry

    register("starting")
    try:
        run(ctl, "-D", data, "-l", root / "server.log", "-w", "-t", "25", "start")
        maintenance, sandbox = asyncio.run(
            _prepare(port, cluster, passwords, check_roles=check_roles)
        )
        created = register("created", sandbox.target)
        try:
            yield sandbox
        finally:
            if json.loads(record.read_bytes()) != created:
                raise IdentityError("cleanup_record")
            asyncio.run(_release(maintenance, sandbox, passwords["qa_manager"]))
            register("released", sandbox.target)
    finally:
        if (data / "postmaster.pid").exists():
            run(ctl, "-D", data, "-m", "smart", "-w", "-t", "25", "stop")
    if root.resolve() != root or root.parent != Path(tempfile.gettempdir()).resolve():
        raise IdentityError("cleanup_directory")
    shutil.rmtree(root)
