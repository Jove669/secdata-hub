"""P1-01 创建租户成员表，保留移除历史。"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tenant_members",
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("role_id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("removed_at", sa.DateTime(timezone=True)),
        sa.Column("removed_by", sa.UUID()),
        sa.Column("id", sa.UUID(), nullable=False, server_default=sa.text("gen_random_uuid()")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tenant_members")),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_tenant_members_tenant_id")
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_tenant_members_user_id")),
        sa.ForeignKeyConstraint(["role_id"], ["roles.id"], name=op.f("fk_tenant_members_role_id")),
        sa.ForeignKeyConstraint(
            ["removed_by"], ["users.id"], name=op.f("fk_tenant_members_removed_by")
        ),
        sa.CheckConstraint(
            "(removed_at IS NULL) = (removed_by IS NULL)",
            name=op.f("ck_tenant_members_removal_pair"),
        ),
        sa.CheckConstraint(
            "removed_at IS NULL OR removed_at >= created_at",
            name=op.f("ck_tenant_members_removal_time"),
        ),
    )
    # 仅限制当前有效的成员。全表唯一会让历史行阻止重新加入。
    op.create_index(
        "uq_tenant_members_active",
        "tenant_members",
        ["tenant_id", "user_id"],
        unique=True,
        postgresql_where=sa.text("removed_at IS NULL"),
    )


def downgrade() -> None:
    # 回到 0004 会永久删除有效成员及移除历史。再升级只能恢复结构。
    op.drop_index("uq_tenant_members_active", table_name="tenant_members")
    op.drop_table("tenant_members")
