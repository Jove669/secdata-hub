"""管理 API 的通用 400 / 500 响应，见 API_SPEC §1.2。"""

import logging
from typing import Any

from fastapi import Request
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError, StarletteHTTPException
from fastapi.responses import JSONResponse, Response

from app.core.logging import get_logger, request_id_ctx

log = get_logger(__name__)


def _management_api(scope: dict[str, Any]) -> bool:
    # 路径只用于区分管理 API 和探针，不能复制到错误体或日志。
    path = scope["path"]
    root = scope.get("root_path", "").rstrip("/")
    if root and path.startswith(root + "/"):
        path = path[len(root) :]
    return path == "/api/v1" or path.startswith("/api/v1/")


def _error_response(
    status: int, code: str, message: str, *, details: list[dict[str, str]] | None = None
) -> JSONResponse:
    # 只从入口已校验的上下文取编号。原始异常可能包含密码、请求体和内部路径。
    error: dict[str, Any] = {"code": code, "message": message}
    if details:
        error["details"] = details
    return JSONResponse(
        status_code=status,
        media_type="application/json; charset=utf-8",
        content={
            "error": error,
            "meta": {"requestId": request_id_ctx.get()},
        },
    )


async def _record_failure(operation: str) -> None:
    # 最高门槛下仍要保留排障编号。只提升这两类事件，不改变其他日志的级别。
    if log.is_enabled_for(logging.ERROR):
        await log.aerror(operation)
    else:
        await log.acritical(operation)


async def _internal_error() -> JSONResponse:
    # 只传固定操作名，错误码和请求、追踪编号由日志配置补入。
    await _record_failure("api_internal_error")
    return _error_response(500, "INTERNAL_ERROR", "服务内部错误，请稍后重试")


def _has_device_type_error(exc: RequestValidationError) -> bool:
    # 只匹配契约登记的位置和错误类型，不读取 input、msg、ctx 或用户提交的值。
    for item in exc.errors():
        if item.get("loc") == ("body", "deviceType") and item.get("type") in (
            "enum",
            "literal_error",
        ):
            return True
    return False


async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    if not _management_api(request.scope):
        return await request_validation_exception_handler(request, exc)
    try:
        known = _has_device_type_error(exc)
    except Exception:
        # 请求已判定为 400。可选详情出错时仍返回通用说明，不重试或回传原异常。
        known = False
    if known:
        return _error_response(
            400,
            "VALIDATION_ERROR",
            "字段 deviceType 取值不在允许范围",
            details=[{"field": "deviceType", "reason": "not_in_enum"}],
        )
    return _error_response(400, "VALIDATION_ERROR", "请求参数不符合要求")


async def http_error(request: Request, exc: StarletteHTTPException) -> Response:
    if _management_api(request.scope):
        # 无法解码的请求体可能由框架直接抛出 HTTP 400。
        if exc.status_code == 400:
            return _error_response(400, "VALIDATION_ERROR", "请求参数不符合要求")
        if exc.status_code == 500:
            return await _internal_error()
    return await http_exception_handler(request, exc)


class ApiErrorMiddleware:
    """在跨域处理内层拦截未处理异常，避免默认 500 继续把原异常抛给服务器。"""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http" or not _management_api(scope):
            await self.app(scope, receive, send)
            return

        started = False

        async def track_send(message: dict[str, Any]) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, track_send)
        except Exception:
            # 取消信号不属于 Exception。发送开始后只能终止，不能再发一份 JSON。
            if started:
                await _record_failure("api_response_interrupted")
                raise RuntimeError("api_response_interrupted") from None
            # 输出模型校验失败也走这里，不能把后端返回值错误归给客户端。
            response = await _internal_error()
            await response(scope, receive, send)
