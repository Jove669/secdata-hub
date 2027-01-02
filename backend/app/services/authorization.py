"""首批管理操作的请求范围。只返回本次操作所需的依据，不得跨事务复用。"""

from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from enum import Enum
from uuid import UUID

from pydantic import SecretBytes, SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.repositories import authorization as store
from app.services.access import AccessError, Action, Identity, authenticate, recheck_token
from app.services.role_seed import GRANTEES, ROLES


class Operation(Enum):
    USERS = "users.list"
    TENANT_READ = "tenant.read"
    TENANT_UPDATE = "tenant.update"
    MEMBER_UPDATE = "member.update"


class ScopeError(Exception):
    """仅对外传递固定错误码。"""


@dataclass(frozen=True)
class RequestScope:
    actor_id: UUID
    operation: Operation
    tenant_id: UUID | None
    target_member_id: UUID | None
    actor_member_id: UUID | None
    role: str
    required: frozenset[str]
    via_platform: bool


def _uuid(value: object) -> UUID:
    if isinstance(value, UUID):
        return value
    if isinstance(value, str):
        try:
            parsed = UUID(value)
            if str(parsed) == value.lower():
                return parsed
        except ValueError:
            pass
    raise ScopeError("VALIDATION_ERROR")


def _target(
    operation: Operation, path: Mapping[str, object], query: Sequence[tuple[str, str]], body: object
) -> tuple[UUID | None, UUID | None]:
    # 仅用于这四个管理操作，接收校验模型丢弃额外字段之前的 JSON。解析样例不走此入口。
    if not isinstance(path, Mapping) or not isinstance(query, (tuple, list)):
        raise ScopeError("VALIDATION_ERROR")
    if any(not isinstance(pair, tuple) or len(pair) != 2 for pair in query):
        raise ScopeError("VALIDATION_ERROR")
    pending = [body]
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            if "tenantId" in item or "tenant_id" in item:
                raise ScopeError("VALIDATION_ERROR")
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)

    if operation is Operation.USERS:
        # 入口必须保留 multi_items() 的全部项，转成 dict 会吞掉重复选择。
        selected = []
        for name, value in query:
            if name == "tenantId":
                selected.append(value)
            elif name not in ("page", "pageSize"):
                raise ScopeError("VALIDATION_ERROR")
        if path or len(selected) > 1:
            raise ScopeError("VALIDATION_ERROR")
        return (_uuid(selected[0]) if selected else None), None
    expected = {"tenantId", "memberId"} if operation is Operation.MEMBER_UPDATE else {"tenantId"}
    if not isinstance(operation, Operation) or set(path) != expected or query:
        raise ScopeError("VALIDATION_ERROR")
    return _uuid(path["tenantId"]), (_uuid(path["memberId"]) if "memberId" in path else None)


async def _basis(
    session: AsyncSession, role_id: UUID | None, scope: str
) -> tuple[str, frozenset[str]] | None:
    if role_id is None:
        return None
    row = await store.grants(session, role_id, scope)
    if row is None:
        return None
    role, actual = row
    if not any(code == role and kind == scope for code, _, kind, _ in ROLES):
        return None
    # 预置矩阵只是上限。库里删掉的权限不能靠代码补回，额外错绑也不能扩权。
    return role, frozenset(code for code in actual if role in GRANTEES.get(code, ()))


async def _resolve(
    session: AsyncSession,
    identity: Identity,
    operation: Operation,
    tenant_id: UUID | None,
    member_id: UUID | None,
    token: SecretStr,
    secret: SecretBytes,
) -> RequestScope:
    writing = operation in (Operation.TENANT_UPDATE, Operation.MEMBER_UPDATE)
    user_id = identity.user_id
    actor = await store.actor(session, user_id, lock=writing)
    if (
        actor is None
        or actor.status != "active"
        or actor.restricted
        or actor.version != identity.auth_version
    ):
        raise AccessError("AUTH_TOKEN_REVOKED")

    status = None
    rows = ()
    if tenant_id is not None:
        status = await store.tenant_status(session, tenant_id, lock=writing)
        if status is not None:
            rows = await store.members(session, tenant_id, user_id, None, lock=writing)
    member = next((m for m in rows if m.user_id == user_id), None)
    platform_id = (
        await store.platform_role(session, user_id, lock=writing) if actor.platform_flag else None
    )
    local = await _basis(session, member.role_id if member else None, "tenant")
    platform = await _basis(session, platform_id, "platform")
    recheck_token(token, secret, identity)
    if tenant_id is not None and not local and not (platform and platform[1]):
        known = frozenset(code for code, _, kind, _ in ROLES if kind == "tenant")
        if not await store.has_membership(session, user_id, known):
            raise ScopeError("AUTHZ_FORBIDDEN")
        raise ScopeError("TENANT_SCOPE_DENIED")

    required = {
        Operation.USERS: {"user:read", "member:read"} if tenant_id is not None else {"user:read"},
        Operation.TENANT_READ: {"tenant:read"},
        Operation.TENANT_UPDATE: {"tenant:write"},
        Operation.MEMBER_UPDATE: {"member:write"},
    }[operation]
    # 同一授权来源必须独立满足全部条件，不能把平台和成员角色拼在一起。
    if local and required <= local[1]:
        role, via_platform = local[0], False
    elif platform and required <= platform[1]:
        role, via_platform = platform[0], True
    else:
        raise ScopeError("AUTHZ_FORBIDDEN")
    # 先确认本次操作有权访问该路径。否则 403/404 差异或等锁都可能透露成员是否存在。
    if tenant_id is not None and status is None:
        raise ScopeError("RESOURCE_NOT_FOUND")
    if member_id is not None:
        # 调用人的授权和租户写锁仍由本事务持有，目标还要单独检查归属和有效期。
        targets = await store.members(session, tenant_id, user_id, member_id, lock=True)
        recheck_token(token, secret, identity)
        if not any(row.id == member_id for row in targets):
            raise ScopeError("RESOURCE_NOT_FOUND")
    if writing and status != "active":
        raise ScopeError("INVALID_STATE_TRANSITION")
    return RequestScope(
        user_id,
        operation,
        tenant_id,
        member_id,
        member.id if member and not via_platform else None,
        role,
        frozenset(required),
        via_platform,
    )


@asynccontextmanager
async def request_scope(
    factory: async_sessionmaker[AsyncSession],
    *,
    token: SecretStr | None,
    secret: SecretBytes,
    operation: Operation,
    path: Mapping[str, object],
    query: Sequence[tuple[str, str]],
    body: object,
) -> AsyncIterator[tuple[AsyncSession, RequestScope]]:
    """调用方按路由固定操作，传原始路径、查询项及解析后的 JSON，业务与必需审计用同一会话。"""
    identity = await authenticate(factory, token, secret, Action.BUSINESS)
    tenant_id, member_id = _target(operation, path, query, body)
    # 身份核验的连接已释放。业务成功与否交给外层事务，不能在 yield 前释放授权锁。
    entered = False
    try:
        async with factory.begin() as session:
            context = await _resolve(
                session, identity, operation, tenant_id, member_id, token, secret
            )
            entered = True
            yield session, context
    except (AccessError, ScopeError):
        raise
    except Exception:
        # 上层业务/提交异常由业务入口分类。仅在构造上下文期间隐藏授权存储故障。
        if entered:
            raise
    else:
        return
    raise ScopeError("DEPENDENCY_UNAVAILABLE")
