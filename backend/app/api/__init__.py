"""API 路由层。

分层纪律（AGENTS.md §2.2、backend/README.md）：
`api`（路由 + 参数校验）→ `services`（业务编排 + 事务）
→ `repositories`（数据访问）→ `models`（ORM）。
路由里不写 SQL，repository 里不写业务判断。
"""
