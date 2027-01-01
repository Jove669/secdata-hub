"""刷新和退出的请求适配。只信任服务端配置与连接上下文，不接收客户端校验结论。"""

import re
import secrets
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv6Address

from fastapi import Request
from pydantic import SecretBytes, SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.services import logout, refresh


class CsrfError(Exception):
    """刷新在调用轮转前被拒绝。退出拒绝由 LogoutError 携带同一错误码。"""


def issue_csrf_token() -> SecretStr:
    """普通登录或轮转提交成功后，另行生成双提交值，不能复用刷新凭证。"""
    return SecretStr(secrets.token_urlsafe(32))


def _trusted_source(request: Request, allowed: frozenset[str]) -> bool:
    origins = request.headers.getlist("origin")
    # 只要头存在就必须核实，空值、null 或重复头不能借 Referer 通过。
    if origins:
        return len(origins) == 1 and origins[0] in allowed
    refs = request.headers.getlist("referer")
    if len(refs) != 1:
        return False
    # 完整匹配到路径或查询分界，不能把域名前缀或用户信息当成来源。
    match = re.fullmatch(r"(https?://[^/?#]+)(?:[/?][^\s\\#,]*)?", refs[0], re.ASCII)
    return bool(match and refs[0].isascii() and refs[0].isprintable() and match[1] in allowed)


@dataclass(frozen=True)
class _Checks:
    refresh_cookie: SecretStr | None
    origin_valid: bool
    csrf_valid: bool


def _check(request: Request, settings: Settings) -> _Checks:
    # Request.cookies 会按名称合并，无法再判断同名值来自一条还是多条 Cookie。
    cookies: dict[str, str] = {}
    ambiguous = False
    for line in request.headers.getlist("cookie"):
        # 代理误用逗号合并时只识别是否携带刷新凭证，绝不拿歧义值通过校验。
        if "," in line:
            ambiguous = True
            line = line.replace(",", ";")
        for pair in line.split(";"):
            name, sep, value = pair.strip(" \t").partition("=")
            key = name.strip(" \t")
            if key not in ("refresh_token", "csrf_token"):
                continue
            if key in cookies or not sep or name != key:
                ambiguous = True
            cookies[key] = value

    raw = cookies.get("refresh_token")
    # 空值和重名仍属于携带 Cookie，退出不能据此改用 Bearer。
    cookie = SecretStr(raw) if raw is not None else None
    csrf = cookies.get("csrf_token", "")
    headers = request.headers.getlist("x-csrf-token")
    valid = (
        not ambiguous
        and len(headers) == 1
        and re.fullmatch(r"[A-Za-z0-9_-]{43}", csrf) is not None
        and re.fullmatch(r"[A-Za-z0-9_-]{43}", headers[0]) is not None
        and secrets.compare_digest(headers[0], csrf)
    )
    return _Checks(cookie, _trusted_source(request, settings.csrf_origins), valid)


async def refresh_request(
    request: Request,
    settings: Settings,
    factory: async_sessionmaker[AsyncSession],
    *,
    secret: SecretBytes,
    peer_ip: IPv4Address | IPv6Address,
    user_agent: str | None,
) -> refresh.Refreshed | refresh.Rejected:
    checks = _check(request, settings)
    # 无效来源连重放处置也不能触发。否则外部请求可能导致有效后继被撤销。
    if not checks.origin_valid or not checks.csrf_valid:
        raise CsrfError("CSRF_TOKEN_INVALID")
    return await refresh.rotate(
        factory, checks.refresh_cookie, secret=secret, peer_ip=peer_ip, user_agent=user_agent
    )


async def logout_request(
    request: Request,
    settings: Settings,
    factory: async_sessionmaker[AsyncSession],
    *,
    bearer: SecretStr | None,
    secret: SecretBytes,
    peer_ip: IPv4Address | IPv6Address,
    user_agent: str | None,
) -> None:
    checks = _check(request, settings)
    # 退出无论成功或拒绝都需要审计，不能在这里直接返回 403。
    await logout.logout(
        factory,
        cookie=checks.refresh_cookie,
        bearer=bearer,
        secret=secret,
        peer_ip=peer_ip,
        user_agent=user_agent,
        origin_valid=checks.origin_valid,
        csrf_valid=checks.csrf_valid,
    )
