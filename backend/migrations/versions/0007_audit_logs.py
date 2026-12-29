"""P1-01 建立审计表和清理成功批次约束。"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "audit_logs",
        sa.Column("actor_id", sa.UUID()),
        sa.Column("actor_username", sa.String(64)),
        sa.Column("tenant_id", sa.UUID()),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("resource_type", sa.String(32), nullable=False),
        sa.Column("resource_id", sa.UUID()),
        sa.Column("result", sa.String(16), nullable=False),
        sa.Column("detail", postgresql.JSONB(none_as_null=True)),
        sa.Column("ip_address", postgresql.INET()),
        sa.Column("user_agent", sa.String(255)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("id", sa.UUID(), nullable=False, server_default=sa.text("gen_random_uuid()")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_logs")),
        # 无已核实身份或单一租户时可留空，禁止级联删除审计或抹去已记录的关联。
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], name=op.f("fk_audit_logs_actor_id")),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_audit_logs_tenant_id")
        ),
        sa.CheckConstraint("result IN ('success', 'failure')", name=op.f("ck_audit_logs_result")),
        sa.CheckConstraint(
            "action <> 'retention.purge' OR result <> 'success' OR resource_id IS NOT NULL",
            name=op.f("ck_audit_logs_purge_batch"),
        ),
    )
    op.create_index(
        "idx_audit_logs_tenant_time", "audit_logs", ["tenant_id", sa.text("created_at DESC")]
    )
    op.create_index(
        "idx_audit_logs_actor_time", "audit_logs", ["actor_id", sa.text("created_at DESC")]
    )
    op.create_index(
        "idx_audit_logs_action_time", "audit_logs", ["action", sa.text("created_at DESC")]
    )
    op.create_index("idx_audit_logs_retention", "audit_logs", ["created_at", "id"])
    # 只限制成功清理。失败后重试仍能登记成功，已有失败记录继续保留。
    op.create_index(
        "uq_audit_logs_purge_batch",
        "audit_logs",
        ["resource_id"],
        unique=True,
        postgresql_where=sa.text("action = 'retention.purge' AND result = 'success'"),
    )


def downgrade() -> None:
    # 降级永久丢失审计及批次证据，再次升级只能恢复空表。
    op.drop_index("uq_audit_logs_purge_batch", table_name="audit_logs")
    op.drop_index("idx_audit_logs_retention", table_name="audit_logs")
    op.drop_index("idx_audit_logs_action_time", table_name="audit_logs")
    op.drop_index("idx_audit_logs_actor_time", table_name="audit_logs")
    op.drop_index("idx_audit_logs_tenant_time", table_name="audit_logs")
    op.drop_table("audit_logs")
