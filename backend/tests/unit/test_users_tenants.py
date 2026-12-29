"""P1-01 注册、类型与冻结迁移之间的契约。"""

from io import StringIO

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

from app.models import Base, register_models

pytestmark = pytest.mark.unit

TABLES_0002 = {"users", "tenants"}
ADDED_0003 = {"roles", "permissions"}
ADDED_0004 = {"user_roles", "role_permissions"}
ADDED_0005 = {"tenant_members"}
ADDED_0006 = {"refresh_tokens"}
ADDED_0007 = {"audit_logs"}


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
    assert (
        set(Base.metadata.tables)
        == TABLES_0002 | ADDED_0003 | ADDED_0004 | ADDED_0005 | ADDED_0006 | ADDED_0007
    )
    for name in TABLES_0002:
        table = Base.metadata.tables[name]
        times = {"created_at", "updated_at", "deleted_at"}
        if table.name == "users":
            times.update({"locked_at", "last_login_at"})
        for name in times:
            assert table.c[name].type.timezone is True
        assert set(table.primary_key.columns.keys()) == {"id"}


def test_dictionary_columns_and_rollback():
    register_models()
    roles = Base.metadata.tables["roles"]
    permissions = Base.metadata.tables["permissions"]
    assert set(roles.c.keys()) == {"id", "code", "name", "description", "scope", "is_system"}
    assert set(permissions.c.keys()) == {"id", "code", "resource", "action", "description"}
    for table in (roles, permissions):
        assert set(table.primary_key.columns.keys()) == {"id"}
        assert {col.name for col in table.columns if col.nullable} == {"description"}
    rollback = _offline("0003:0002", down=True)
    assert rollback.count("DROP TABLE") == 2
    assert rollback.index("DROP TABLE permissions") < rollback.index("DROP TABLE roles")


def test_association_keys_and_rollback():
    register_models()
    for name, references in {
        "user_roles": {"user_id": "users.id", "role_id": "roles.id"},
        "role_permissions": {"role_id": "roles.id", "permission_id": "permissions.id"},
    }.items():
        table = Base.metadata.tables[name]
        assert table.c.keys() == table.primary_key.columns.keys() == list(references)
        assert all(not col.nullable for col in table.columns)
        assert len(table.foreign_key_constraints) == 2
        assert {fk.parent.name: fk.target_fullname for fk in table.foreign_keys} == references
    rollback = _offline("0004:0003", down=True)
    assert rollback.count("DROP TABLE") == 2
    assert rollback.index("DROP TABLE role_permissions") < rollback.index("DROP TABLE user_roles")


def test_membership_keys_and_partial_index():
    register_models()
    table = Base.metadata.tables["tenant_members"]
    assert set(table.c.keys()) == {
        "id",
        "tenant_id",
        "user_id",
        "role_id",
        "created_at",
        "removed_at",
        "removed_by",
    }
    assert table.primary_key.columns.keys() == ["id"]
    assert {col.name for col in table.columns if col.nullable} == {"removed_at", "removed_by"}
    assert table.c.created_at.type.timezone and table.c.removed_at.type.timezone
    assert {fk.parent.name: fk.target_fullname for fk in table.foreign_keys} == {
        "tenant_id": "tenants.id",
        "user_id": "users.id",
        "role_id": "roles.id",
        "removed_by": "users.id",
    }
    # 部分索引单独生成 SQL，CreateTable 不会包含它。
    (index,) = table.indexes
    ddl = str(CreateIndex(index).compile(dialect=postgresql.dialect()))
    assert ddl == (
        "CREATE UNIQUE INDEX uq_tenant_members_active ON tenant_members "
        "(tenant_id, user_id) WHERE removed_at IS NULL"
    )
    sql = _offline("0004:0005")
    assert sql.count("CREATE UNIQUE INDEX") == 1
    assert ddl + ";" in sql
    assert "UNIQUE (" not in sql
    rollback = _offline("0005:0004", down=True)
    assert rollback.count("DROP TABLE") == 1
    assert rollback.index("DROP INDEX uq_tenant_members_active") < rollback.index(
        "DROP TABLE tenant_members"
    )


def test_refresh_chain_keys_indexes_and_rollback():
    register_models()
    table = Base.metadata.tables["refresh_tokens"]
    assert set(table.c.keys()) == {
        "id",
        "user_id",
        "token_hash",
        "family_id",
        "parent_id",
        "issued_at",
        "expires_at",
        "revoked_at",
        "revoked_reason",
        "replaced_by_id",
        "user_agent",
        "ip_address",
        "created_at",
    }
    assert table.primary_key.columns.keys() == ["id"]
    assert {col.name for col in table.columns if col.nullable} == {
        "parent_id",
        "revoked_at",
        "revoked_reason",
        "replaced_by_id",
        "user_agent",
        "ip_address",
    }
    assert all(
        table.c[name].type.timezone
        for name in ("issued_at", "expires_at", "revoked_at", "created_at")
    )
    sql = _offline("0005:0006")
    assert "token_hash CHAR(64) NOT NULL" in sql
    assert "UNIQUE (token_hash)" in sql
    assert "UNIQUE (id, user_id, family_id)" in sql
    for pointer in ("parent_id", "replaced_by_id"):
        assert (
            f"FOREIGN KEY({pointer}, user_id, family_id) REFERENCES refresh_tokens "
            "(id, user_id, family_id) MATCH SIMPLE ON DELETE NO ACTION"
        ) in sql
    assert len(table.indexes) == sql.count("CREATE INDEX") == 3
    rollback = _offline("0006:0005", down=True)
    assert rollback.count("DROP TABLE") == 1
    for index in table.indexes:
        ddl = str(CreateIndex(index).compile(dialect=postgresql.dialect()))
        assert ddl + ";" in sql
        assert rollback.index(f"DROP INDEX {index.name}") < rollback.index(
            "DROP TABLE refresh_tokens"
        )


def test_audit_keys_indexes_and_rollback():
    register_models()
    table = Base.metadata.tables["audit_logs"]
    assert table.primary_key.columns.keys() == ["id"]
    assert {col.name for col in table.columns if not col.nullable} == {
        "id",
        "action",
        "resource_type",
        "result",
        "created_at",
    }
    assert {col.name for col in table.columns if col.nullable} == {
        "actor_id",
        "actor_username",
        "tenant_id",
        "resource_id",
        "detail",
        "ip_address",
        "user_agent",
    }
    assert table.c.created_at.type.timezone
    assert table.c.detail.type.none_as_null
    assert {fk.parent.name: fk.target_fullname for fk in table.foreign_keys} == {
        "actor_id": "users.id",
        "tenant_id": "tenants.id",
    }
    sql = _offline("0006:0007")
    assert "detail JSONB" in sql and "ip_address INET" in sql
    assert sql.count("CREATE INDEX") == 4 and sql.count("CREATE UNIQUE INDEX") == 1
    assert (
        "CREATE UNIQUE INDEX uq_audit_logs_purge_batch ON audit_logs (resource_id) "
        "WHERE action = 'retention.purge' AND result = 'success';"
    ) in sql
    assert len(table.indexes) == 5
    rollback = _offline("0007:0006", down=True)
    assert rollback.count("DROP TABLE") == 1
    for index in table.indexes:
        assert str(CreateIndex(index).compile(dialect=postgresql.dialect())) + ";" in sql
        assert rollback.index(f"DROP INDEX {index.name}") < rollback.index("DROP TABLE audit_logs")


@pytest.mark.parametrize(
    ("revision", "tables"),
    [
        ("0001:0002", TABLES_0002),
        ("0002:0003", ADDED_0003),
        ("0003:0004", ADDED_0004),
        ("0004:0005", ADDED_0005),
        ("0005:0006", ADDED_0006),
        ("0006:0007", ADDED_0007),
    ],
)
def test_offline_schema_matches_registered_models(revision, tables):
    register_models()
    sql = _offline(revision)
    assert sql.count("CREATE TABLE") == len(tables)
    for name in tables:
        table = Base.metadata.tables[name]
        ddl = str(CreateTable(table).compile(dialect=postgresql.dialect()))
        # 无需约束声明顺序相同，但每列、默认值、约束名及表达式均须一致。
        actual = sql.split(f"CREATE TABLE {table.name} (")[1].split(");")[0]
        expected = ddl.split(f"CREATE TABLE {table.name} (")[1].rsplit(")", 1)[0]
        assert _definitions(actual) == _definitions(expected)


def _definitions(body: str) -> list[str]:
    return sorted(line.strip().removesuffix(",") for line in body.splitlines() if line.strip())
