"""审计记录。身份核实、字段过滤和事务提交由写入服务负责。"""

from datetime import datetime
from ipaddress import IPv4Address, IPv6Address
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UUIDPrimaryKeyMixin


class AuditLog(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        CheckConstraint("result IN ('success', 'failure')", name="result"),
        # 唯一索引默认允许多个 NULL，成功清理必须另行要求批次编号。
        CheckConstraint(
            "action <> 'retention.purge' OR result <> 'success' OR resource_id IS NOT NULL",
            name="purge_batch",
        ),
        Index("idx_audit_logs_tenant_time", "tenant_id", text("created_at DESC")),
        Index("idx_audit_logs_actor_time", "actor_id", text("created_at DESC")),
        Index("idx_audit_logs_action_time", "action", text("created_at DESC")),
        Index("idx_audit_logs_retention", "created_at", "id"),
        # 失败尝试也需保留，普通资源可以多次被操作，只有成功清理按批次去重。
        Index(
            "uq_audit_logs_purge_batch",
            "resource_id",
            unique=True,
            postgresql_where=text("action = 'retention.purge' AND result = 'success'"),
        ),
    )

    actor_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    actor_username: Mapped[str | None] = mapped_column(String(64))
    tenant_id: Mapped[UUID | None] = mapped_column(ForeignKey("tenants.id"))
    action: Mapped[str] = mapped_column(String(64))
    resource_type: Mapped[str] = mapped_column(String(32))
    resource_id: Mapped[UUID | None]
    result: Mapped[str] = mapped_column(String(16))
    # 缺省摘要写 SQL NULL，避免被当成已提供的 JSON 值。
    detail: Mapped[dict[str, object] | None] = mapped_column(JSONB(none_as_null=True))
    ip_address: Mapped[IPv4Address | IPv6Address | None] = mapped_column(INET)
    user_agent: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
