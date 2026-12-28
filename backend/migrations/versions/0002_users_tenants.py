"""P1-01 创建用户与租户。修订 0002，前置 0001。"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def _common_columns():
    # 每张表使用新的列对象。冻结此版本定义，后续 ORM 改动不影响历史重放。
    return (
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
    )


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("username", sa.String(64), nullable=False),
        sa.Column("email", sa.String(254)),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("display_name", sa.String(64)),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("must_change_password", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("auth_version", sa.BigInteger(), nullable=False, server_default=sa.text("1")),
        sa.Column("locked_at", sa.DateTime(timezone=True)),
        sa.Column("is_platform_admin", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("last_login_at", sa.DateTime(timezone=True)),
        sa.Column(
            "failed_login_count", sa.SmallInteger(), nullable=False, server_default=sa.text("0")
        ),
        *_common_columns(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("username", name=op.f("uq_users_username")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
        sa.CheckConstraint(
            "status IN ('active', 'disabled', 'locked')", name=op.f("ck_users_status")
        ),
        sa.CheckConstraint("auth_version > 0", name=op.f("ck_users_auth_version")),
        sa.CheckConstraint(
            "failed_login_count BETWEEN 0 AND 5", name=op.f("ck_users_failed_login_count")
        ),
        sa.CheckConstraint(
            "(status = 'locked' AND locked_at IS NOT NULL AND failed_login_count = 5) OR "
            "(status <> 'locked' AND locked_at IS NULL AND failed_login_count < 5)",
            name=op.f("ck_users_lock_state"),
        ),
    )
    op.create_table(
        "tenants",
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("contact_name", sa.String(64)),
        sa.Column("contact_email", sa.String(254)),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="Asia/Shanghai"),
        sa.Column("remark", sa.Text()),
        *_common_columns(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tenants")),
        sa.UniqueConstraint("code", name=op.f("uq_tenants_code")),
        sa.CheckConstraint(
            "status IN ('active', 'disabled', 'archived')", name=op.f("ck_tenants_status")
        ),
    )


def downgrade() -> None:
    # 删除两表会永久丢失其中的数据。重新升级只能恢复结构。
    op.drop_table("tenants")
    op.drop_table("users")
