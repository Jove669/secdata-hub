"""权限字典。完整权限码和资源动作组合都能唯一定位一项权限。"""

from sqlalchemy import String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UUIDPrimaryKeyMixin


class Permission(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "permissions"
    # 同一资源可有多个动作，但换一个权限码也不能重复登记同一组合。
    __table_args__ = (UniqueConstraint("resource", "action"),)

    code: Mapped[str] = mapped_column(String(64), unique=True)
    resource: Mapped[str] = mapped_column(String(32))
    action: Mapped[str] = mapped_column(String(32))
    description: Mapped[str | None] = mapped_column(String(128))
