"""登录审计的输入边界。真实提交和回滚另由 PostgreSQL 验证。"""

import asyncio
import traceback
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.services import audit
from app.services.audit import AuditWriteError, LoginOutcome, record_login

pytestmark = pytest.mark.unit


async def test_caller_must_start_transaction():
    async with AsyncSession() as session:
        with pytest.raises(AuditWriteError):
            await record_login(session, outcome=LoginOutcome.INVALID_CREDENTIALS, user_id=None)
        assert not session.in_transaction()


@pytest.mark.parametrize(
    ("outcome", "target"),
    [
        (LoginOutcome.SUCCESS, None),
        ("success", UUID(int=1)),
        ("untrusted-input", None),
        (LoginOutcome.INVALID_CREDENTIALS, "untrusted-input"),
    ],
)
async def test_bad_inputs_rejected_before_sql(outcome, target, monkeypatch):
    lookup, append = AsyncMock(), AsyncMock()
    monkeypatch.setattr(audit, "lookup_username", lookup)
    monkeypatch.setattr(audit, "insert_login", append)
    async with AsyncSession() as session, session.begin():
        with pytest.raises(AuditWriteError) as exc:
            await record_login(session, outcome=outcome, user_id=target)
    assert "untrusted-input" not in str(exc.value)
    lookup.assert_not_awaited()
    append.assert_not_awaited()


@pytest.mark.parametrize("outcome", [LoginOutcome.ACCOUNT_LOCKED, LoginOutcome.RATE_LIMITED])
async def test_rejection_does_not_claim_identity(outcome, monkeypatch):
    account = UUID(int=1)
    append = AsyncMock(return_value=UUID(int=2))
    monkeypatch.setattr(audit, "lookup_username", AsyncMock(return_value="lin"))
    monkeypatch.setattr(audit, "insert_login", append)
    async with AsyncSession() as session, session.begin():
        assert await record_login(session, outcome=outcome, user_id=account) == UUID(int=2)
        append.assert_awaited_once_with(
            session,
            actor_id=None,
            actor_username=None,
            resource_id=account,
            result="failure",
            detail={"reason": outcome.value},
        )


@pytest.mark.parametrize("operation", ["lookup_username", "insert_login"])
async def test_storage_failure_stops_caller_without_sql_details(operation, monkeypatch):
    monkeypatch.setattr(audit, "lookup_username", AsyncMock(return_value="lin"))
    monkeypatch.setattr(audit, operation, AsyncMock(side_effect=SQLAlchemyError("private-marker")))
    async with AsyncSession() as session:
        with pytest.raises(AuditWriteError) as exc:
            async with session.begin():
                await record_login(session, outcome=LoginOutcome.SUCCESS, user_id=UUID(int=1))
        assert not session.in_transaction()
    assert "private-marker" not in "".join(traceback.format_exception(exc.value))


async def test_cancelled_write_propagates(monkeypatch):
    monkeypatch.setattr(audit, "insert_login", AsyncMock(side_effect=asyncio.CancelledError))
    async with AsyncSession() as session:
        with pytest.raises(asyncio.CancelledError):
            async with session.begin():
                await record_login(session, outcome=LoginOutcome.INVALID_CREDENTIALS, user_id=None)
        assert not session.in_transaction()
