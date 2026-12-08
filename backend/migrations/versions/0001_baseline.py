"""baseline: 空基线迁移

Revision ID: 0001
Revises:
Create Date: 2026-12-08

P0 阶段**不创建任何业务表**（业务表在 P1 起按 docs/DATA_MODEL.md 逐阶段迁移）。
此迁移的唯一作用是建立版本链起点，并验证：

    alembic upgrade head
    alembic downgrade base

两条命令在空库上都能成功，且 `alembic_version` 表被正确维护。
"""

from __future__ import annotations

from collections.abc import Sequence

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 有意为空：P0 无业务表。
    pass


def downgrade() -> None:
    pass
