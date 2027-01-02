"""只读取用户列表的展示列。平台与单租户入口分开，不用空租户推断全量。"""

from uuid import UUID

from sqlalchemy import BigInteger, bindparam, func, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.tenant_member import TenantMember
from app.models.user import User


async def tenant_users(session: AsyncSession, tenant_id: UUID, *, offset: int, size: int):
    # 用 EXISTS 表达“当前仍在此租户”，不展开用户在其他租户和历史任职的行。
    member = (
        select(TenantMember.id)
        .where(
            TenantMember.tenant_id == tenant_id,
            TenantMember.user_id == User.id,
            TenantMember.removed_at.is_(None),
        )
        .exists()
    )
    visible = select(User.id, User.username, User.display_name).where(
        User.deleted_at.is_(None), member
    )
    return await _page(session, visible, offset, size)


async def platform_users(session: AsyncSession, *, offset: int, size: int):
    visible = select(User.id, User.username, User.display_name, User.status).where(
        User.deleted_at.is_(None)
    )
    return await _page(session, visible, offset, size)


async def _page(session: AsyncSession, visible, offset: int, size: int):
    # 一条语句共享同一快照。若分两次执行，期间移除成员可能让总数与本页不一致。
    scoped = visible.cte("visible_users")
    totals = select(func.count().label("total")).select_from(scoped).subquery()
    page = (
        select(scoped)
        .order_by(scoped.c.id)
        .offset(bindparam("row_offset", offset, type_=BigInteger))
        .limit(size)
        .subquery()
    )
    # 计数始终有一行。越过末页时保留该行，但不能把右侧的空列当作用户。
    statement = (
        select(totals.c.total, page).select_from(totals.outerjoin(page, true())).order_by(page.c.id)
    )
    rows = (await session.execute(statement)).all()
    return rows[0].total, [row for row in rows if row.id is not None]
