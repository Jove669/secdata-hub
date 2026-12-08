# backend —— 管理 API

> 状态：**未实现**（P0 建骨架，P1 起实现业务）
> 上级：[README](../README.md)　｜　设计：[ARCHITECTURE §3](../docs/ARCHITECTURE.md)　｜　接口：[API_SPEC](../docs/API_SPEC.md)　｜　表：[DATA_MODEL](../docs/DATA_MODEL.md)

## 职责

模块化单体的 FastAPI 应用，提供 `/api/v1` 全部管理接口：认证、用户与角色、租户、设备、接入配置、解析模板、事件查询、下游目标、投递记录、指标、审计、报告。

## 边界（越界即错）

- **不接收日志正文**。日志接入在 `collector/`，本服务不监听 Syslog/HTTP ingest 端口。
- **不做解析**。解析在 `processor/`。
- **不发下游**。转发在 `dispatcher/`。
- 本服务可以读事件表用于展示，但不写 `normalized_events`（那是 Processor 的职责）。

## 目录

```
app/
├── main.py            # 应用入口、路由挂载、中间件、异常处理
├── api/v1/            # 路由层：参数校验 + 调用 service + 组装响应，不写 SQL
├── core/              # 配置、日志、安全、依赖注入（get_db / get_current_user / require_permission）
├── models/            # SQLAlchemy ORM 模型（与 DATA_MODEL 一一对应）
├── schemas/           # Pydantic 请求/响应模型（camelCase 对外）
├── repositories/      # 数据访问；方法签名强制携带 tenant 范围
├── services/          # 业务编排 + 事务边界 + 审计写入
└── modules/           # 领域模块（auth/iam/tenant/device/parser_template/...）
migrations/            # Alembic
tests/                 # unit / integration / e2e
```

分层纪律：`api` 不写 SQL，`repositories` 不写业务判断，`services` 不依赖 `Request`。

## 关键约束

- 每个查询必须带租户作用域；不提供"不带租户条件"的 repository 方法。
- `tenant_id` 只来自认证上下文，绝不来自请求体。
- 权限码判定与租户范围判定**两者都要**；跨租户时按目标租户重算权限，不能用 `/auth/me` 返回的并集。
- 认证：access token 15 分钟（Bearer），refresh token 7 天（HttpOnly Cookie，库里只存 SHA-256 哈希，轮转 + 重放吊销），**不引入 Redis 黑名单**（`DEC-006`）。
- `/auth/refresh` `/auth/logout` 必须过 `require_csrf` 依赖；其余接口只认 `Authorization` 头（`DEC-007`）。
- 错误统一走 `{ "error": { "code", "message", "details" } }`，不泄漏堆栈。
- 时间统一 UTC `timestamptz`。

## 待实现清单

见 [DEVELOPMENT_PLAN](../docs/DEVELOPMENT_PLAN.md) 的 P0-02~P0-05、P1~P7。
