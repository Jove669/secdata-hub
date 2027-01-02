"""授权输入边界、存储异常及成员仓储的租户限定。"""

import asyncio
import secrets
import traceback
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from pydantic import SecretBytes
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.repositories import authorization as store
from app.services import authorization as auth
from app.services.access import AccessError, Identity, issue_access
from app.services.authorization import Operation, ScopeError

pytestmark = pytest.mark.unit
A, B, USER = [UUID(int=i) for i in range(1, 4)]


@pytest.mark.parametrize(
    "op,path,query,body",
    [
        (Operation.TENANT_READ, {}, [], None),
        (Operation.TENANT_READ, {"tenantId": "broken"}, [], None),
        (Operation.TENANT_READ, {"tenantId": A}, [("tenantId", str(A))], None),
        (Operation.MEMBER_UPDATE, {"tenantId": A}, [], None),
        (
            Operation.MEMBER_UPDATE,
            {"tenantId": A, "memberId": B},
            [],
            {"nested": [{"tenant_id": None}]},
        ),
        (Operation.TENANT_UPDATE, {"tenantId": A}, [], {"tenantId": str(A)}),
        (Operation.TENANT_UPDATE, {"tenantId": A, "memberId": B}, [], None),
        (Operation.USERS, {}, [("tenantId", str(A))] * 2, None),
        (Operation.USERS, {}, [("tenantId", str(A)), ("tenantId", str(B))], None),
        (Operation.USERS, {"tenantId": A}, [], None),
        (Operation.USERS, {}, [("scope", "all")], None),
        (Operation.USERS, {}, [("tenant_id", str(A))], None),
        (Operation.USERS, {}, [("tenantId", "")], None),
        (Operation.USERS, {}, {"tenantId": str(A)}, None),
        ("users.list", {"tenantId": A}, [], None),
    ],
)
def test_reject_scope_inputs(op, path, query, body):
    with pytest.raises(ScopeError, match="^VALIDATION_ERROR$"):
        auth._target(op, path, query, body)


def test_only_users_allows_omitted_target():
    assert auth._target(Operation.USERS, {}, [("page", "2")], None) == (None, None)
    assert auth._target(Operation.USERS, {}, [("tenantId", str(A))], None) == (A, None)
    assert auth._target(
        Operation.MEMBER_UPDATE,
        {"tenantId": A, "memberId": str(B)},
        [],
        {"roleCode": "customer_viewer"},
    ) == (A, B)


@pytest.mark.parametrize("lock", [True, False])
async def test_member_query_limits_both_sides(lock):
    session = AsyncMock()
    session.execute.return_value = []
    assert await store.members(session, A, USER, B, lock=lock) == ()
    stmt = session.execute.await_args.args[0]
    sql = str(stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))
    assert f"tenant_members.tenant_id = '{A}'" in sql
    assert "AND tenant_members.removed_at IS NULL AND (tenant_members.user_id =" in sql
    assert f"OR tenant_members.id = '{B}')" in sql
    assert ("FOR UPDATE" in sql) is lock


async def test_authentication_precedes_missing_target():
    with pytest.raises(AccessError, match="^AUTH_REQUIRED$"):
        async with auth.request_scope(
            async_sessionmaker(),
            token=None,
            secret=SecretBytes(secrets.token_bytes(32)),
            operation=Operation.TENANT_READ,
            path={},
            query=[],
            body=None,
        ):
            pytest.fail("未认证不能取得上下文")


async def test_scope_fault_and_cancellation(monkeypatch):
    key = SecretBytes(secrets.token_bytes(32))
    identity = Identity(USER, 1, False)
    monkeypatch.setattr(auth, "authenticate", AsyncMock(return_value=identity))
    marker = secrets.token_urlsafe(24)
    read = AsyncMock(side_effect=RuntimeError(marker))
    monkeypatch.setattr(store, "actor", read)

    async def run():
        async with auth.request_scope(
            async_sessionmaker(),
            token=issue_access(identity, key),
            secret=key,
            operation=Operation.TENANT_READ,
            path={"tenantId": A},
            query=[],
            body=None,
        ):
            pytest.fail("故障不能放行")

    with pytest.raises(ScopeError, match="^DEPENDENCY_UNAVAILABLE$") as caught:
        await run()
    assert marker not in "".join(traceback.format_exception(caught.value))
    read.side_effect = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        await run()
