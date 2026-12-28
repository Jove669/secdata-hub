"""角色字典。角色与具体用户的关系由后续关联表维护。"""

from sqlalchemy import CheckConstraint, String, Text, false
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UUIDPrimaryKeyMixin


class Role(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "roles"
    __table_args__ = (CheckConstraint("scope IN ('platform', 'tenant')", name="scope"),)

    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(64))
    description: Mapped[str | None] = mapped_column(Text)
    # 未指定范围时只记录为租户级。是否能在具体租户使用仍需后端判权。
    scope: Mapped[str] = mapped_column(String(16), server_default="tenant")
    is_system: Mapped[bool] = mapped_column(server_default=false())
