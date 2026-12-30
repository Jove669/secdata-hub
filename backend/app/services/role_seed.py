"""P1-02：初始化全局授权矩阵，禁止通过重跑修复或扩大存量授权。"""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.repositories.role_seed import Catalog, acquire_seed_lock, insert_catalog, read_catalog

# DATA_MODEL §3.6。每个权限都显式列角色，新增角色或权限不会继承任何默认授权。
PLATFORM, MSSP, DELIVERY, OPS, VIEWER = (
    "platform_admin",
    "mssp_admin",
    "delivery_engineer",
    "operations_engineer",
    "customer_viewer",
)
ROLES = {
    (PLATFORM, "Platform Admin", "platform", True),
    (MSSP, "MSSP Admin", "tenant", True),
    (DELIVERY, "Delivery Engineer", "tenant", True),
    (OPS, "Operations Engineer", "tenant", True),
    (VIEWER, "Customer Viewer", "tenant", True),
}
GRANTEES = {
    "user:write": (PLATFORM,),
    "user:read": (PLATFORM, MSSP),
    "role:read": (PLATFORM, MSSP),
    "tenant:read": (PLATFORM, MSSP, DELIVERY, OPS, VIEWER),
    "device:read": (PLATFORM, MSSP, DELIVERY, OPS, VIEWER),
    "metrics:read": (PLATFORM, MSSP, DELIVERY, OPS, VIEWER),
    "report:read": (PLATFORM, MSSP, DELIVERY, OPS, VIEWER),
    "tenant:write": (PLATFORM, MSSP),
    "member:read": (PLATFORM, MSSP),
    "member:write": (PLATFORM, MSSP),
    "device:write": (PLATFORM, MSSP, DELIVERY),
    "ingestion:write": (PLATFORM, MSSP, DELIVERY),
    "template:read": (PLATFORM, MSSP, DELIVERY),
    "template:write": (PLATFORM, MSSP, DELIVERY),
    "template:test": (PLATFORM, MSSP, DELIVERY),
    "template:publish": (PLATFORM, MSSP, DELIVERY),
    "template:bind": (PLATFORM, MSSP, DELIVERY),
    "destination:read": (PLATFORM, MSSP, DELIVERY),
    "destination:write": (PLATFORM, MSSP, DELIVERY),
    "report:create": (PLATFORM, MSSP, DELIVERY),
    "event:read": (PLATFORM, MSSP, DELIVERY, OPS),
    "delivery:read": (PLATFORM, MSSP, DELIVERY, OPS),
    "event:read:all": (PLATFORM,),
    "delivery:retry": (PLATFORM, MSSP, OPS),
    "audit:read": (PLATFORM, MSSP, OPS),
    "report:export": (PLATFORM, MSSP, DELIVERY, VIEWER),
}


class SeedConflict(Exception):
    """授权数据与预置清单不符。"""


class SeedBusy(Exception):
    """已有初始化事务，稍后重试。"""


def expected_catalog() -> Catalog:
    permissions = set()
    for code in GRANTEES:
        # 跨租户事件列表是独立动作，不能从普通读取推导。
        resource, action = ("event", "read_all") if code == "event:read:all" else code.split(":")
        permissions.add((code, resource, action))
    grants = {(role, code) for code, roles in GRANTEES.items() for role in roles}
    return Catalog(ROLES.copy(), permissions, grants)


async def seed_roles(factory: async_sessionmaker[AsyncSession]) -> bool:
    """提交成功返回 True，已匹配返回 False，异常由事务上下文回滚。"""
    expected = expected_catalog()
    async with factory.begin() as session:
        if not await acquire_seed_lock(session):
            raise SeedBusy
        current = await read_catalog(session)
        if current == expected:
            return False
        # 任一表非空都可能已有真实授权，补缺可能恢复刚被撤销的权限。
        if any(current):
            raise SeedConflict
        await insert_catalog(session, expected)
        if await read_catalog(session) != expected:
            raise SeedConflict
    return True
