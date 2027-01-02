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
_Case = Literal[
    "TC-DB-002",
    "TC-DB-010",
    "mode_a",
    "mode_b",
    "mode_b_audit",
    "mode_b_seed",
    "mode_b_admin",
    "mode_b_login",
    "mode_b_scope",
    "mode_c",
]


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


async def _create_target(manager: asyncpg.Connection, cluster: str) -> DatabaseIdentity:
    # CREATE 本身裁决同名竞争。只有创建成功的调用方才能登记 OID。
    try:
        await manager.execute("CREATE DATABASE qa_run ALLOW_CONNECTIONS false")
    except asyncpg.DuplicateDatabaseError:
        raise IdentityError("database_exists") from None
    target = await _identity(manager, cluster, "qa_run", "qa_manager")
    await manager.execute("REVOKE ALL ON DATABASE qa_run FROM PUBLIC")
    await manager.execute("ALTER DATABASE qa_run ALLOW_CONNECTIONS true")
    return target


async def _prepare(port: int, cluster: str, passwords: dict[str, str], *, case: _Case):
    check_roles = case in {"TC-DB-002", "TC-DB-010"}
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
        target = await _create_target(manager, cluster)
    async with _session(port, "qa_run", "qa_manager", passwords, cluster) as owner:
        await verify_identity(owner, target, "qa_manager", "manager")
        await owner.execute("GRANT CREATE ON SCHEMA public TO qa_migrate")
        if case == "mode_c":
            # 空库只开放给迁移角色，不预建 sample，也不向应用发放任何身份。
            await owner.execute("GRANT CONNECT ON DATABASE qa_run TO qa_migrate")
            return maintenance, Sandbox(target, None, port, {})
        if case in {"mode_b_audit", "mode_b_seed", "mode_b_admin", "mode_b_login", "mode_b_scope"}:
            # 模式 B 的业务库从空库迁移，应用权限在核准修订和对象后单独授予。
            await owner.execute("GRANT CONNECT ON DATABASE qa_run TO qa_migrate, qa_app")
            return maintenance, Sandbox(target, None, port, {"qa_app": passwords["qa_app"]})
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


async def _target_present(manager: asyncpg.Connection, target: DatabaseIdentity) -> bool:
    # 改名和同名替换都必须继续核对归属，只有名字、OID 同时消失才确认已回收。
    return await manager.fetchval(
        "SELECT EXISTS (SELECT FROM pg_catalog.pg_database WHERE datname=$1 OR oid=$2)",
        target.database,
        target.database_oid,
    )


async def _drop_target(manager: asyncpg.Connection, target: DatabaseIdentity) -> None:
    if target.database != "qa_run":
        raise IdentityError("cleanup_ownership")
    await confirm_ownership(manager, target)
    if await manager.fetchval(
        "SELECT EXISTS (SELECT FROM pg_catalog.pg_stat_activity WHERE datid = $1)",
        target.database_oid,
    ):
        raise IdentityError("cleanup_busy")
    # 不使用 FORCE。复核后若有新连接，仍由 PostgreSQL 拒绝删除。
    await manager.execute("DROP DATABASE qa_run")


@dataclass
class _Allocation:
    """仅由资源管理进程持有。文件是复核依据，不能单独授权回收。"""

    sandbox: Sandbox
    maintenance: DatabaseIdentity
    password: str = field(repr=False)
    record: Path
    created: dict
    migration_password: str | None = field(default=None, repr=False)
    state: str = field(default="created", init=False)

    @asynccontextmanager
    async def manager(self) -> AsyncIterator[asyncpg.Connection]:
        async with _session(
            self.sandbox.port,
            "postgres",
            "qa_manager",
            {"qa_manager": self.password},
            self.maintenance.cluster_name,
        ) as manager:
            await verify_identity(manager, self.maintenance, "qa_manager", "manager")
            yield manager

    def _check_record(self, expected: str) -> None:
        if self.state != expected or self.created["pid"] != os.getpid():
            raise IdentityError("cleanup_state")
        current = {**self.created, "state": expected}
        try:
            matches = json.loads(self.record.read_bytes()) == current
        except (OSError, ValueError):
            matches = False
        if not matches:
            raise IdentityError("cleanup_record")

    def _transition(self, expected: str, state: str) -> None:
        self._check_record(expected)
        # 状态切换不会把凭证写入磁盘，也不会在中断时留下半份登记。
        _write_record(self.record, {**self.created, "state": state})
        self.state = state

    async def mark_pending(self) -> None:
        await asyncio.to_thread(self._transition, "created", "pending_review")

    async def release(self, *, recover: bool = False) -> None:
        # 先留待核验记录。即使 DROP 的结果因断连无法确认，也不得当成已回收。
        if recover:
            await asyncio.to_thread(self._check_record, "pending_review")
        else:
            await self.mark_pending()
        target = self.sandbox.target
        if (
            target.database != "qa_run"
            or target.cluster_name != self.maintenance.cluster_name
            or self.created["target"] != target.model_dump()
        ):
            raise IdentityError("cleanup_ownership")
        async with self.manager() as manager:
            if not recover or await _target_present(manager, target):
                await _drop_target(manager, target)
                if await _target_present(manager, target):
                    raise IdentityError("cleanup_incomplete")
        await asyncio.to_thread(self._transition, "pending_review", "released")


def _write_record(record: Path, entry: dict) -> None:
    temporary = record.with_suffix(".tmp")
    with temporary.open("x", encoding="utf-8") as output:
        json.dump(entry, output)
    temporary.replace(record)


@contextmanager
def isolated_postgres(
    bin_dir: Path, *, case: Literal["TC-DB-002", "mode_a", "mode_b"]
) -> Iterator[Sandbox]:
    """应用测试只取得分配的应用身份。"""
    with _managed_postgres(bin_dir, case=case) as allocation:
        yield allocation.sandbox


@contextmanager
def _managed_postgres(bin_dir: Path, *, case: _Case) -> Iterator[_Allocation]:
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
    check_roles = case in {"TC-DB-002", "TC-DB-010"}
    prefix = {
        "TC-DB-002": "tc002_",
        "TC-DB-010": "tc010_",
        "mode_a": "mode_a_",
        "mode_b": "mode_b_",
        "mode_b_audit": "mode_b_audit_",
        "mode_b_seed": "mode_b_seed_",
        "mode_b_admin": "mode_b_admin_",
        "mode_b_login": "mode_b_login_",
        "mode_b_scope": "mode_b_scope_",
        "mode_c": "mode_c_",
    }[case]
    cluster = prefix + secrets.token_hex(12)
    root = Path(tempfile.mkdtemp(prefix=cluster + "_"))
    data = root / "data"
    record = root / "allocation.json"
    clients = (*_CLIENTS, "qa_other") if check_roles else ("qa_app",)
    if case == "mode_c":
        clients = ()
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
        _write_record(record, entry)
        return entry

    register("starting")
    allocation = None
    try:
        run(ctl, "-D", data, "-l", root / "server.log", "-w", "-t", "25", "start")
        maintenance, sandbox = asyncio.run(_prepare(port, cluster, passwords, case=case))
        created = register("created", sandbox.target)
        allocation = _Allocation(
            sandbox,
            maintenance,
            passwords["qa_manager"],
            record,
            created,
            migration_password=passwords["qa_migrate"]
            if case
            in {
                "mode_c",
                "mode_b_audit",
                "mode_b_seed",
                "mode_b_admin",
                "mode_b_login",
                "mode_b_scope",
            }
            else None,
        )
        try:
            yield allocation
        finally:
            if allocation.state == "created":
                asyncio.run(allocation.release())
        if allocation.state != "released":
            raise IdentityError("cleanup_pending")
    finally:
        if root.resolve() != root or root.parent != Path(tempfile.gettempdir()).resolve():
            raise IdentityError("cleanup_directory")
        if (data / "postmaster.pid").exists():
            run(ctl, "-D", data, "-m", "smart", "-w", "-t", "25", "stop")
        elif allocation is not None:
            raise IdentityError("cleanup_stop_unconfirmed")
        # 测试体抛错也要完成收尾。未确认回收或停服失败时保留现场。
        if allocation is not None and allocation.state == "released":
            allocation._check_record("released")
            shutil.rmtree(root)
