"""只导入基座时保持 P0 空元数据。需要完整表集合的入口显式注册。"""

from app.models.base import (
    Base,
    SoftDeleteMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)

__all__ = ["Base", "SoftDeleteMixin", "TimestampMixin", "UUIDPrimaryKeyMixin", "register_models"]


def register_models() -> None:
    """类定义执行时注册到同一份 Base.metadata，重复导入不会重复建表。"""
    from app.models import (  # noqa: F401
        audit_log,
        permission,
        refresh_token,
        role,
        role_permission,
        tenant,
        tenant_member,
        user,
        user_role,
    )
