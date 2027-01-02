"""GET /users 响应白名单，不从 ORM 实体批量导出字段。"""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class UserItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    username: str
    display_name: str | None = Field(serialization_alias="displayName")


class PlatformUserItem(UserItem):
    status: Literal["active", "disabled", "locked"]


class PageInfo(BaseModel):
    page: int
    page_size: int = Field(serialization_alias="pageSize")
    total: int
    total_pages: int = Field(serialization_alias="totalPages")


class ResponseMeta(BaseModel):
    request_id: str = Field(serialization_alias="requestId")
    trace_id: UUID = Field(serialization_alias="traceId")


class UserList(BaseModel):
    data: list[PlatformUserItem | UserItem]
    page: PageInfo
    meta: ResponseMeta
