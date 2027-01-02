"""访问令牌只确定身份和用途，业务请求仍须单独校验租户与权限。"""

from dataclasses import dataclass
from enum import Enum
from time import time
from uuid import UUID

import jwt
from pydantic import SecretBytes, SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.repositories.access import read_state

_LIFETIME = 900
_CLAIMS = {"sub", "iat", "exp", "auth_version", "purpose"}


class Action(Enum):
    """由服务端路由选定。刷新和携带 Cookie 的退出必须另走 CSRF 校验。"""

    ME = "me"
    CHANGE_PASSWORD = "change_password"
    LOGOUT_WITHOUT_COOKIE = "logout_without_cookie"
    LOGOUT_ALL = "logout_all"
    BUSINESS = "business"


_RESTRICTED = {Action.ME, Action.CHANGE_PASSWORD, Action.LOGOUT_WITHOUT_COOKIE}


class AccessError(Exception):
    """只携带可映射至 API 契约的固定错误码。"""


class RestrictedAccess(AccessError):
    """仅在账户和令牌均已核实后，供受限操作的拒绝审计使用。"""

    def __init__(self, user_id: UUID):
        super().__init__("PASSWORD_CHANGE_REQUIRED")
        self.user_id = user_id


@dataclass(frozen=True)
class Identity:
    user_id: UUID
    auth_version: int
    must_change_password: bool


def _key(secret: SecretBytes) -> bytes:
    if not isinstance(secret, SecretBytes) or len(secret.get_secret_value()) < 32:
        raise AccessError("DEPENDENCY_UNAVAILABLE")
    return secret.get_secret_value()


def issue_access(identity: Identity, secret: SecretBytes) -> SecretStr:
    """只接受持锁复核后的内部身份，调用方必须等提交确认后才能交付。"""
    now = int(time())
    payload = {
        "sub": str(identity.user_id),
        "iat": now,
        "exp": now + _LIFETIME,
        "auth_version": identity.auth_version,
        "purpose": "password_change" if identity.must_change_password else "access",
    }
    try:
        return SecretStr(jwt.encode(payload, _key(secret), algorithm="HS256"))
    except Exception:
        raise AccessError("DEPENDENCY_UNAVAILABLE") from None


def _verify(token: SecretStr, secret: SecretBytes) -> Identity:
    key = _key(secret)
    try:
        # 只接受本服务的签名算法。时间在下方按严格整数秒与固定寿命一起判断，
        # 防止无效用途或缺版本的令牌被误报成可刷新的“已过期”。
        parsed = jwt.decode_complete(
            token.get_secret_value(),
            key,
            algorithms=["HS256"],
            options={"require": sorted(_CLAIMS), "verify_exp": False, "verify_iat": False},
        )
        data = parsed["payload"]
        user_id = UUID(data["sub"])
        issued, expires = data["iat"], data["exp"]
        version, purpose = data["auth_version"], data["purpose"]
        now = int(time())
        if (
            parsed["header"] != {"alg": "HS256", "typ": "JWT"}
            or set(data) != _CLAIMS
            or str(user_id) != data["sub"]
            # Python 中 True == 1，不能把布尔值当作有效版本或时间。
            or type(version) is not int
            or not 0 < version < 2**63
            or type(issued) is not int
            or type(expires) is not int
            or not 0 < issued <= now
            or expires != issued + _LIFETIME
            or purpose not in ("access", "password_change")
        ):
            raise ValueError
    except jwt.exceptions.InvalidKeyError:
        # 签验配置故障不应被误判成用户的令牌失效，也不能转发库的异常内容。
        raise AccessError("DEPENDENCY_UNAVAILABLE") from None
    except (
        jwt.InvalidTokenError,
        ValueError,
        TypeError,
        AttributeError,
        OverflowError,
        RecursionError,
    ):
        raise AccessError("AUTH_TOKEN_REVOKED") from None
    if now >= expires:
        raise AccessError("AUTH_TOKEN_EXPIRED")
    return Identity(user_id, version, purpose == "password_change")


async def authenticate(
    factory: async_sessionmaker[AsyncSession],
    token: SecretStr | None,
    secret: SecretBytes,
    action: Action,
) -> Identity:
    """每次请求新建只读查询。禁止用密码核验结果或缓存替代这里的账户复核。"""
    if token is None:
        raise AccessError("AUTH_REQUIRED")
    identity = _verify(token, secret)
    try:
        async with factory() as session:
            state = await read_state(session, identity.user_id)
    except Exception:
        # 包括连接建立和释放失败。取消信号继续向上传播。
        raise AccessError("DEPENDENCY_UNAVAILABLE") from None

    # 必须先确认令牌仍然有效。解除改密要求也不能让旧受限令牌自动升级。
    if (
        state is None
        or state.status != "active"
        or state.auth_version != identity.auth_version
        or state.must_change_password != identity.must_change_password
    ):
        raise AccessError("AUTH_TOKEN_REVOKED")
    if not isinstance(action, Action) or (
        identity.must_change_password and action not in _RESTRICTED
    ):
        if identity.must_change_password:
            raise RestrictedAccess(identity.user_id)
        raise AccessError("AUTHZ_FORBIDDEN")
    return identity


def recheck_token(token: SecretStr, secret: SecretBytes, identity: Identity) -> None:
    """调用方持锁复核账户，另验等待期间的令牌时效，不再借第二条数据库连接。"""
    if _verify(token, secret) != identity:
        raise AccessError("AUTH_TOKEN_REVOKED")
