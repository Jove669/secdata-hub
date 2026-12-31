"""刷新记录仓储。只接收摘要，事务由持有用户行锁的服务管理。"""

from datetime import datetime
from uuid import UUID

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.refresh_token import RefreshToken


async def insert_initial(
    session: AsyncSession,
    *,
    user_id: UUID,
    family_id: UUID,
    digest: str,
    issued_at: datetime,
    expires_at: datetime,
) -> None:
    # 链首没有前驱和后继。用 RETURNING 确认写入一行，不能把零行当成签发成功。
    statement = (
        insert(RefreshToken.__table__)
        .values(
            user_id=user_id,
            family_id=family_id,
            token_hash=digest,
            issued_at=issued_at,
            expires_at=expires_at,
        )
        # 冲突时不触发可能携带摘要的唯一约束报错。零行仍由 scalar_one 拒绝并回滚。
        .on_conflict_do_nothing(index_elements=[RefreshToken.token_hash])
        .returning(RefreshToken.id)
    )
    (await session.execute(statement)).scalar_one()
