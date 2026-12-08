"""`/api/v1` 路由聚合。

P0 阶段此处为空：认证、租户、设备、模板、事件、投递等模块按 P1–P7 逐步挂载
（见 docs/DEVELOPMENT_PLAN.md）。**不要为了"看起来完整"先建空路由返回假数据。**
"""

from fastapi import APIRouter

api_v1_router = APIRouter(prefix="/api/v1")
