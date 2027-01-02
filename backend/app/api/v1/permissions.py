"""首批管理操作的 FastAPI 依赖。业务函数和操作都由路由注册方指定。"""

import json
import re
from collections.abc import Awaitable, Callable
from contextlib import suppress

from fastapi import Request
from fastapi.responses import JSONResponse
from pydantic import SecretBytes, SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.errors import _error_response, _internal_error, _record_failure
from app.services.authorization import Operation, RequestScope, ScopeError, permission_scope

_ROUTES = {
    Operation.USERS: ("GET", "/api/v1/users"),
    Operation.TENANT_READ: ("GET", "/api/v1/tenants/{tenantId}"),
    Operation.TENANT_UPDATE: ("PATCH", "/api/v1/tenants/{tenantId}"),
    Operation.MEMBER_UPDATE: ("PATCH", "/api/v1/tenants/{tenantId}/members/{memberId}"),
}
_ERRORS = {
    "AUTH_REQUIRED": (401, "请先登录"),
    "AUTH_TOKEN_REVOKED": (401, "登录已失效"),
    "AUTH_TOKEN_EXPIRED": (401, "登录已过期"),
    "PASSWORD_CHANGE_REQUIRED": (403, "请先修改密码"),
    "AUTHZ_FORBIDDEN": (403, "无操作权限"),
    "TENANT_SCOPE_DENIED": (403, "无权访问该租户"),
    "RESOURCE_NOT_FOUND": (404, "资源不存在"),
    "VALIDATION_ERROR": (400, "请求参数不符合要求"),
    "INVALID_STATE_TRANSITION": (400, "当前状态不允许该操作"),
}


def _bearer(request: Request) -> SecretStr | None:
    headers = request.headers.getlist("authorization")
    if not headers:
        return None
    scheme, _, value = headers[0].partition(" ")
    if (
        len(headers) != 1
        or scheme.lower() != "bearer"
        or not re.fullmatch(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+){2}", value)
    ):
        # 用无效凭证走统一的匿名拒绝路径，不尝试备选头。
        return SecretStr("")
    return SecretStr(value)


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError
    return data


async def _body(request: Request) -> object:
    raw = await request.body()
    if not raw:
        return None
    try:
        # 默认 JSON 解码会让重复键的后值掩盖嵌套的归属声明。
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        raise ScopeError("VALIDATION_ERROR") from None


def require_permission(
    operation: Operation,
    *,
    factory: async_sessionmaker[AsyncSession],
    secret: SecretBytes,
    handle: Callable[[AsyncSession, RequestScope, object], Awaitable[JSONResponse]],
) -> Callable[[Request], Awaitable[JSONResponse]]:
    """用 Depends 包装本依赖，端点原样返回其结果，禁止在端点中另行执行业务。"""
    route = _ROUTES[operation]

    async def execute(request: Request) -> JSONResponse:
        try:
            # 若把修改入口误配成读取依赖，启动后的请求也不能按较低权限执行。
            if (request.method, request.scope["route"].path) != route:
                raise ScopeError("DEPENDENCY_UNAVAILABLE")
            async with permission_scope(
                factory,
                token=_bearer(request),
                secret=secret,
                operation=operation,
                path=request.path_params,
                query=request.query_params.multi_items(),
                read_body=lambda: _body(request),
            ) as (session, context, body):
                response = await handle(session, context, body)
                if (
                    type(response) is not JSONResponse
                    or not 200 <= response.status_code < 300
                    or response.background is not None
                ):
                    raise ScopeError("DEPENDENCY_UNAVAILABLE")
            # 退出事务后再交给框架发送，提交确认丢失时不会提前发出成功响应。
            return response
        except ScopeError as exc:
            code = str(exc)
        if code == "INTERNAL_ERROR":
            return await _internal_error()
        if code in _ERRORS:
            status, message = _ERRORS[code]
            return _error_response(status, code, message)
        with suppress(Exception):
            await _record_failure("permission_unavailable")
        return _error_response(503, "DEPENDENCY_UNAVAILABLE", "服务暂时不可用")

    return execute
