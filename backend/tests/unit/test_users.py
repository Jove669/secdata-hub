"""P1-09 用户列表的输入、仓储投影和权限边界。"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import UUID

import pytest
from sqlalchemy.dialects import postgresql

from app.repositories import users
from app.services.authorization import Operation, RequestScope, ScopeError, UserPage, _pagination
from app.services.users import list_users

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "raw", ["", "0", "-1", "+1", "01", " 1", "1.0", "1e2", "１", "1" * 5000, "2147483648"]
)
def test_users_invalid_page(raw):
    with pytest.raises(ScopeError, match="^VALIDATION_ERROR$"):
        _pagination(Operation.USERS, [("page", raw)])


def test_users_pagination_bounds():
    assert _pagination(Operation.USERS, []) == UserPage(1, 20)
    assert _pagination(Operation.USERS, [("page", "2147483647"), ("pageSize", "100")]) == UserPage(
        2147483647, 100
    )
    for name in ("page", "pageSize"):
        with pytest.raises(ScopeError, match="^VALIDATION_ERROR$"):
            _pagination(Operation.USERS, [(name, "1"), (name, "1")])
    with pytest.raises(ScopeError, match="^VALIDATION_ERROR$"):
        _pagination(Operation.USERS, [("pageSize", "101")])


@pytest.mark.parametrize("tenant", [True, False])
async def test_users_projection_and_count(tenant):
    session = AsyncMock()
    session.execute.return_value = Mock()
    session.execute.return_value.all.return_value = [SimpleNamespace(total=9, id=None)]
    if tenant:
        result = await users.tenant_users(session, UUID(int=1), offset=10, size=2)
    else:
        result = await users.platform_users(session, offset=10, size=2)
    assert result == (9, [])
    session.execute.assert_awaited_once()
    sql = str(session.execute.await_args.args[0].compile(dialect=postgresql.dialect()))
    assert "users.deleted_at IS NULL" in sql
    assert all(
        name not in sql
        for name in (
            "password_hash",
            "email",
            "auth_version",
            "must_change_password",
            "failed_login_count",
            "locked_at",
            "last_login_at",
            "is_platform_admin",
        )
    )
    if tenant:
        assert "users.status" not in sql
        assert "tenant_members.removed_at IS NULL" in sql
        assert "tenant_members.user_id = users.id" in sql
        assert "tenant_members.tenant_id =" in sql
    else:
        assert "users.status" in sql and "tenant_members" not in sql


@pytest.mark.parametrize(
    ("op", "target", "platform", "required"),
    [
        (Operation.USERS, None, False, {"user:read"}),
        (Operation.USERS, UUID(int=2), True, {"user:read"}),
        (Operation.USERS, None, True, {"member:read"}),
        (Operation.TENANT_READ, None, True, {"user:read"}),
    ],
)
async def test_users_reject_incomplete_scope(op, target, platform, required):
    scope = RequestScope(
        UUID(int=1),
        op,
        target,
        None,
        None,
        "mssp_admin",
        frozenset(required),
        platform,
        UserPage(1, 20),
    )
    session = AsyncMock()
    with pytest.raises(ScopeError, match="^AUTHZ_FORBIDDEN$"):
        await list_users(session, scope)
    session.execute.assert_not_awaited()
