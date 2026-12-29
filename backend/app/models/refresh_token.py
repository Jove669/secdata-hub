"""一次登录中的单条刷新记录。签发、轮转和撤销由认证服务负责。"""

from datetime import datetime
from ipaddress import IPv4Address, IPv6Address
from uuid import UUID

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UUIDPrimaryKeyMixin


class RefreshToken(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "refresh_tokens"
    __table_args__ = (
        # PostgreSQL 要求被引用的完整列组合有唯一约束，仅 id 主键不够。
        UniqueConstraint("id", "user_id", "family_id"),
        # 两个方向都校验用户和登录族。首尾可留空，不能单删仍被引用的记录。
        ForeignKeyConstraint(
            ["parent_id", "user_id", "family_id"],
            ["refresh_tokens.id", "refresh_tokens.user_id", "refresh_tokens.family_id"],
            match="SIMPLE",
            ondelete="NO ACTION",
        ),
        ForeignKeyConstraint(
            ["replaced_by_id", "user_id", "family_id"],
            ["refresh_tokens.id", "refresh_tokens.user_id", "refresh_tokens.family_id"],
            match="SIMPLE",
            ondelete="NO ACTION",
        ),
        CheckConstraint(
            "revoked_reason IN ('rotated', 'logout', 'password_change', 'user_disabled', "
            "'account_locked', 'reuse_detected', 'admin_revoke')",
            name="revoked_reason",
        ),
        Index("idx_refresh_tokens_family", "family_id"),
        Index(
            "idx_refresh_tokens_user_active",
            "user_id",
            "expires_at",
            postgresql_where=text("revoked_at IS NULL"),
        ),
        # 单行过期只提供候选，保留期和可删性必须按整族复核。
        Index("idx_refresh_tokens_expiry", "expires_at", "family_id"),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    # 只接收服务端计算的 SHA-256 十六进制摘要，列类型不会自动散列。
    token_hash: Mapped[str] = mapped_column(CHAR(64), unique=True)
    family_id: Mapped[UUID]
    parent_id: Mapped[UUID | None]
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_reason: Mapped[str | None] = mapped_column(String(24))
    replaced_by_id: Mapped[UUID | None]
    user_agent: Mapped[str | None] = mapped_column(String(255))
    ip_address: Mapped[IPv4Address | IPv6Address | None] = mapped_column(INET)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
