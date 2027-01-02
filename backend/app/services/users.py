"""按本次权限依赖核实的范围读取用户。"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories import users
from app.schemas.users import PageInfo, PlatformUserItem, UserItem
from app.services.authorization import Operation, RequestScope, ScopeError


async def list_users(session: AsyncSession, scope: RequestScope) -> tuple[list[UserItem], PageInfo]:
    page = scope.page
    if scope.operation is not Operation.USERS or page is None or "user:read" not in scope.required:
        raise ScopeError("AUTHZ_FORBIDDEN")
    offset = (page.number - 1) * page.size
    # 平台管理员也可能只查甲公司。先看已核实的目标，再决定能否读平台总表。
    if scope.tenant_id is not None:
        if "member:read" not in scope.required:
            raise ScopeError("AUTHZ_FORBIDDEN")
        total, rows = await users.tenant_users(
            session, scope.tenant_id, offset=offset, size=page.size
        )
        item = UserItem
    elif scope.via_platform:
        total, rows = await users.platform_users(session, offset=offset, size=page.size)
        item = PlatformUserItem
    else:
        raise ScopeError("AUTHZ_FORBIDDEN")

    data = [item.model_validate(row) for row in rows]
    info = PageInfo(
        page=page.number,
        page_size=page.size,
        total=total,
        total_pages=(total + page.size - 1) // page.size,
    )
    return data, info
