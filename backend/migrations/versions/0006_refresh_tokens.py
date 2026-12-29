"""P1-01 创建刷新令牌表，限制前后记录的用户和登录族。"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "refresh_tokens",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("token_hash", sa.CHAR(64), nullable=False),
        sa.Column("family_id", sa.UUID(), nullable=False),
        sa.Column("parent_id", sa.UUID()),
        sa.Column(
            "issued_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_reason", sa.String(24)),
        sa.Column("replaced_by_id", sa.UUID()),
        sa.Column("user_agent", sa.String(255)),
        sa.Column("ip_address", postgresql.INET()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("id", sa.UUID(), nullable=False, server_default=sa.text("gen_random_uuid()")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_refresh_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_refresh_tokens_token_hash")),
        sa.UniqueConstraint(
            "id", "user_id", "family_id", name=op.f("uq_refresh_tokens_id_user_id_family_id")
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_refresh_tokens_user_id")),
        # 首尾允许空指针。非空引用必须在同一账号的同一次登录内。
        sa.ForeignKeyConstraint(
            ["parent_id", "user_id", "family_id"],
            ["refresh_tokens.id", "refresh_tokens.user_id", "refresh_tokens.family_id"],
            name=op.f("fk_refresh_tokens_parent_id"),
            match="SIMPLE",
            ondelete="NO ACTION",
        ),
        sa.ForeignKeyConstraint(
            ["replaced_by_id", "user_id", "family_id"],
            ["refresh_tokens.id", "refresh_tokens.user_id", "refresh_tokens.family_id"],
            name=op.f("fk_refresh_tokens_replaced_by_id"),
            match="SIMPLE",
            ondelete="NO ACTION",
        ),
        sa.CheckConstraint(
            "revoked_reason IN ('rotated', 'logout', 'password_change', 'user_disabled', "
            "'account_locked', 'reuse_detected', 'admin_revoke')",
            name=op.f("ck_refresh_tokens_revoked_reason"),
        ),
    )
    op.create_index("idx_refresh_tokens_family", "refresh_tokens", ["family_id"])
    op.create_index(
        "idx_refresh_tokens_user_active",
        "refresh_tokens",
        ["user_id", "expires_at"],
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.create_index("idx_refresh_tokens_expiry", "refresh_tokens", ["expires_at", "family_id"])


def downgrade() -> None:
    # 降级永久删除刷新记录及重放证据。再次升级只能恢复结构。
    op.drop_index("idx_refresh_tokens_expiry", table_name="refresh_tokens")
    op.drop_index("idx_refresh_tokens_user_active", table_name="refresh_tokens")
    op.drop_index("idx_refresh_tokens_family", table_name="refresh_tokens")
    op.drop_table("refresh_tokens")
