"""ORM 基类与通用 Mixin（P0：只建基座，不建业务表）。

字段规范见 docs/DATA_MODEL.md §1：UUID 主键、timestamptz、软删除、tenant_id。
命名规范写进 `MetaData.naming_convention`，让约束名由数据库自动生成且可预测，
避免 Alembic 迁移出现 `None` 或随机约束名。
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, MetaData, func, text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING_CONVENTION = {
    "ix": "idx_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """所有 ORM 模型的基类。"""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class UUIDPrimaryKeyMixin:
    """UUID 主键，默认由数据库生成（PostgreSQL 13+ 内置 gen_random_uuid）。"""

    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )


class TimestampMixin:
    """创建/更新时间。应用层不手动赋值，交给数据库默认值与 onupdate。"""

    # 只靠 datetime 注解会生成无时区列，无法保留不同时区输入对应的同一瞬间。
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class SoftDeleteMixin:
    """软删除（仅配置类表使用；事件类表不做软删除）。"""

    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
