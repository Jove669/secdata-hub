"""用户列表路由。由应用装配方提供受信任的会话工厂与验签密钥。"""

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import SecretBytes
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.v1.permissions import require_permission
from app.core.logging import request_id_ctx, trace_id_ctx
from app.schemas.users import ResponseMeta, UserList
from app.services.authorization import Operation, RequestScope
from app.services.users import list_users


async def _list(session: AsyncSession, context: RequestScope, body: object) -> JSONResponse:
    data, page = await list_users(session, context)
    # 在提交前完成白名单校验和序列化。追踪编号只能来自应用建立的请求上下文。
    result = UserList(
        data=data,
        page=page,
        meta=ResponseMeta(request_id=request_id_ctx.get(), trace_id=trace_id_ctx.get()),
    )
    return JSONResponse(
        result.model_dump(mode="json", by_alias=True), media_type="application/json; charset=utf-8"
    )


def users_router(factory: async_sessionmaker[AsyncSession], secret: SecretBytes) -> APIRouter:
    router = APIRouter()
    dependency = require_permission(Operation.USERS, factory=factory, secret=secret, handle=_list)

    @router.get("/api/v1/users", response_model=UserList)
    async def users(result: JSONResponse = Depends(dependency)) -> JSONResponse:
        return result

    return router
