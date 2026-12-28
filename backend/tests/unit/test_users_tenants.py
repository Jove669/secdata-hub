"""P1-01 注册、类型与冻结迁移之间的契约。"""

from io import StringIO

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from app.models import Base, register_models

pytestmark = pytest.mark.unit


def _offline(revision: str, *, down: bool = False) -> str:
    output = StringIO()
    # 离线编译不载入 fileConfig，避免修改其他单测的日志配置。
    config = Config(output_buffer=output)
    config.set_main_option("script_location", "backend/migrations")
    operation = command.downgrade if down else command.upgrade
    operation(config, revision, sql=True)
    return output.getvalue()


def test_empty_baseline_and_business_rollback():
    baseline = _offline("0001")
    assert baseline.count("CREATE TABLE") == 1
    assert "CREATE TABLE alembic_version" in baseline
    rollback = _offline("0002:0001", down=True)
    assert rollback.index("DROP TABLE tenants") < rollback.index("DROP TABLE users")
    assert "DROP TABLE alembic_version" not in rollback


def test_registered_business_tables_and_timestamps():
    register_models()
    register_models()
    assert set(Base.metadata.tables) == {"users", "tenants"}
    for table in Base.metadata.tables.values():
        times = {"created_at", "updated_at", "deleted_at"}
        if table.name == "users":
            times.update({"locked_at", "last_login_at"})
        for name in times:
            assert table.c[name].type.timezone is True
        assert set(table.primary_key.columns.keys()) == {"id"}


def test_offline_schema_matches_registered_models():
    register_models()
    sql = _offline("0001:0002")
    assert sql.count("CREATE TABLE") == 2
    for table in Base.metadata.tables.values():
        ddl = str(CreateTable(table).compile(dialect=postgresql.dialect()))
        # 无需约束声明顺序相同，但每列、默认值、约束名及表达式均须一致。
        actual = sql.split(f"CREATE TABLE {table.name} (")[1].split(");")[0]
        expected = ddl.split(f"CREATE TABLE {table.name} (")[1].rsplit(")", 1)[0]
        assert _definitions(actual) == _definitions(expected)


def _definitions(body: str) -> list[str]:
    return sorted(line.strip().removesuffix(",") for line in body.splitlines() if line.strip())
