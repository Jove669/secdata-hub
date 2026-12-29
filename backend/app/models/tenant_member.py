"""用户在某个租户的一次成员关系。"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UUIDPrimaryKeyMixin


class TenantMember(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "tenant_members"
    __table_args__ = (
        CheckConstraint("(removed_at IS NULL) = (removed_by IS NULL)", name="removal_pair"),
        CheckConstraint("removed_at IS NULL OR removed_at >= created_at", name="removal_time"),
        # 历史行退出唯一性检查，重新加入才能创建新记录。换角色不能绕过有效关系限制。
        Index(
            "uq_tenant_members_active",
            "tenant_id",
            "user_id",
            unique=True,
            postgresql_where=text("removed_at IS NULL"),
        ),
    )

    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id"))
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    # 外键只保证角色存在，写入前仍须由服务层确认是租户角色。
    role_id: Mapped[UUID] = mapped_column(ForeignKey("roles.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    removed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
