"""P1-01 建立角色与权限字典。角色、权限及映射数据由 P1-02 准备。"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "roles",
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("scope", sa.String(16), nullable=False, server_default="tenant"),
        sa.Column("is_system", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("id", sa.UUID(), nullable=False, server_default=sa.text("gen_random_uuid()")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_roles")),
        sa.UniqueConstraint("code", name=op.f("uq_roles_code")),
        sa.CheckConstraint("scope IN ('platform', 'tenant')", name=op.f("ck_roles_scope")),
    )
    op.create_table(
        "permissions",
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("resource", sa.String(32), nullable=False),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("description", sa.String(128)),
        sa.Column("id", sa.UUID(), nullable=False, server_default=sa.text("gen_random_uuid()")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_permissions")),
        sa.UniqueConstraint("code", name=op.f("uq_permissions_code")),
        sa.UniqueConstraint("resource", "action", name=op.f("uq_permissions_resource_action")),
    )


def downgrade() -> None:
    # 退回 0002 会永久删除两张字典表中的记录，重新升级只能恢复表结构。
    op.drop_table("permissions")
    op.drop_table("roles")
