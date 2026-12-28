"""平台用户。成员关系另表维护。"""

from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, SmallInteger, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, SoftDeleteMixin, TimestampMixin, UUIDPrimaryKeyMixin


class User(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'disabled', 'locked')", name="status"),
        CheckConstraint("auth_version > 0", name="auth_version"),
        CheckConstraint("failed_login_count BETWEEN 0 AND 5", name="failed_login_count"),
        # 第五次失败须一次写齐三个字段，避免留下已达上限却仍可用的账户。
        CheckConstraint(
            "(status = 'locked' AND locked_at IS NOT NULL AND failed_login_count = 5) OR "
            "(status <> 'locked' AND locked_at IS NULL AND failed_login_count < 5)",
            name="lock_state",
        ),
    )

    username: Mapped[str] = mapped_column(String(64), unique=True)
    email: Mapped[str | None] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    display_name: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), server_default="active")
    must_change_password: Mapped[bool] = mapped_column(server_default=text("true"))
    auth_version: Mapped[int] = mapped_column(BigInteger, server_default=text("1"))
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_platform_admin: Mapped[bool] = mapped_column(server_default=text("false"))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failed_login_count: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))
