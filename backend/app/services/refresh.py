"""普通登录的刷新凭证首发。调用方负责用户行锁、登录审计和提交。"""

import secrets
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import UUID, uuid4

from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.refresh import insert_initial


async def issue_initial_refresh(session: AsyncSession, user_id: UUID) -> SecretStr:
    """仅在普通用户通过锁内复核后调用，提交前不得向客户端交付。"""
    if not session.in_transaction() or not session.is_active:
        raise RuntimeError("刷新凭证首发需要有效事务")
    # 每次普通登录建立独立的族。摘要用于精确查找，随机原文不能传入 SQL。
    token = SecretStr(secrets.token_urlsafe(32))
    digest = sha256(token.get_secret_value().encode("ascii")).hexdigest()
    # 在拿到用户锁后取同一个 UTC 时刻，避免等待行锁消耗凭证有效期。
    issued_at = datetime.now(UTC)
    await insert_initial(
        session,
        user_id=user_id,
        family_id=uuid4(),
        digest=digest,
        issued_at=issued_at,
        expires_at=issued_at + timedelta(days=7),
    )
    return token
