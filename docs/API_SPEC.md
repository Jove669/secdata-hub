# SecData Hub API 接口规范

> 文档版本：V1.2
> 文档状态：**设计草案（未实现，无路由代码）**
> 最后更新：2026-12-08
> 上级索引：[INDEX.md](INDEX.md)　｜　架构依据：[ARCHITECTURE.md](ARCHITECTURE.md)　｜　数据结构：[DATA_MODEL.md](DATA_MODEL.md)

本文件是**对外契约**。接口行为一旦实现，本文件必须与代码一致；行为变更先改本文件并记录，再改代码。FastAPI 自动生成的 OpenAPI 是本文档的机械视图，**业务语义、错误码、权限要求以本文件为准**。

---

## 1. 通用约定

| 项 | 约定 |
|---|---|
| 基础路径 | `/api/v1`（运维探针除外） |
| 内容类型 | `application/json; charset=utf-8` |
| 认证 | `Authorization: Bearer <access_token>` |
| 追踪 | 请求头可带 `X-Request-Id`，响应必回显；服务端生成 `trace_id` 并贯穿日志 |
| 时间格式 | ISO 8601 + UTC，如 `2026-12-08T07:30:00Z`（存储与时区规则见 `DATA_MODEL.md`） |
| ID 格式 | UUID 字符串 |
| 命名 | 请求/响应字段 camelCase；数据库 snake_case；转换在 schema 层 |
| 字符集 | 所有文本 UTF-8；日志正文按原样返回，前端负责显示 |

### 1.1 成功响应

```json
{
  "data": { "...": "..." },
  "meta": { "requestId": "uuid", "traceId": "uuid" }
}
```

列表响应：

```json
{
  "data": [ { "...": "..." } ],
  "page": { "page": 1, "pageSize": 50, "total": 128, "totalPages": 3 },
  "meta": { "requestId": "uuid" }
}
```

### 1.2 错误响应

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "字段 deviceType 取值不在允许范围",
    "details": [ { "field": "deviceType", "reason": "not_in_enum" } ]
  },
  "meta": { "requestId": "uuid" }
}
```

规则：

- `code` 稳定可编程，`message` 面向人且可国际化，`details` 可选。
- **绝不返回数据库异常堆栈、SQL、内部路径、密钥、完整日志正文**。
- 4xx 表示请求/权限/状态问题，5xx 表示服务端故障；不得用 200 包裹失败。

### 1.3 错误码表

| HTTP | code | 含义 |
|---|---|---|
| 400 | `VALIDATION_ERROR` | 参数校验失败 |
| 400 | `INVALID_STATE_TRANSITION` | 当前状态不允许该操作（如对已发布版本再发布） |
| 401 | `AUTH_REQUIRED` | 未携带 Token |
| 401 | `AUTH_INVALID_CREDENTIALS` | 用户名或密码错误 |
| 401 | `AUTH_TOKEN_EXPIRED` | Access Token 过期，应调 `/auth/refresh` |
| 401 | `AUTH_TOKEN_REVOKED` | Access Token 已失效（用户被禁用等） |
| 401 | `REFRESH_TOKEN_INVALID` | Cookie 缺失、格式非法或查无记录 |
| 401 | `REFRESH_TOKEN_EXPIRED` | Refresh Token 已过期，需重新登录 |
| 401 | `REFRESH_TOKEN_REVOKED` | Refresh Token 已登出/改密/被撤销 |
| 401 | `REFRESH_TOKEN_REUSED` | **检测到重放**：该家族已全部吊销，强制重新登录并触发安全告警 |
| 403 | `CSRF_TOKEN_INVALID` | Cookie 认证接口缺少或错配 CSRF token / Origin 不匹配 |
| 403 | `AUTHZ_FORBIDDEN` | 有身份但无该操作权限 |
| 403 | `TENANT_SCOPE_DENIED` | 无权访问该租户（跨租户访问） |
| 403 | `ACCOUNT_LOCKED` | 账户锁定或已禁用 |
| 404 | `RESOURCE_NOT_FOUND` | 资源不存在**或无权可见**（不泄露存在性） |
| 409 | `CONFLICT` | 唯一约束冲突 / 并发更新冲突 |
| 409 | `DEVICE_DISABLED` | 设备已停用，接入被拒 |
| 409 | `LAST_ADMIN_PROTECTED` | 不允许移除/禁用最后一个平台管理员 |
| 413 | `PAYLOAD_TOO_LARGE` | 请求体超限 |
| 422 | `UNPROCESSABLE_ENTITY` | 语义正确但业务上不可处理 |
| 429 | `RATE_LIMITED` | 超过速率限制，响应含 `Retry-After` |
| 500 | `INTERNAL_ERROR` | 未预期错误（记录 traceId） |
| 503 | `DEPENDENCY_UNAVAILABLE` | PG/Redis 不可用 |
| 504 | `UPSTREAM_TIMEOUT` | 依赖超时（如下游连通性测试） |

### 1.4 分页与查询限制

| 场景 | 方式 | 默认 | 上限 |
|---|---|---|---|
| 配置类列表（租户/设备/模板/目标） | `page` + `pageSize` | 20 | 100 |
| 事件类列表（原始/标准/隔离/投递） | 时间范围 + `before`（keyset） 或 `page`（V1 简化实现） | `pageSize=50` | 200 |
| 时间范围 | `from` / `to`（ISO 8601） | 最近 24h | 单次跨度 ≤ 31 天 |

超过上限必须返回 `400 VALIDATION_ERROR`，**不允许静默截断**（静默截断会让人误判数据完整性）。

### 1.5 并发与幂等

- 可并发修改的资源返回 `version`（整数乐观锁）；`PATCH` 可带 `If-Match: <version>`，不匹配返回 `409 CONFLICT`。
- 创建类接口可选支持 `Idempotency-Key` 请求头（阶段 2 起对设备/目标创建启用）。
- `POST /deliveries/{id}/retry` 天然可重复调用，但每次调用都写审计。

### 1.6 权限模型

每个端点标注所需**权限码**（能力）与**租户范围**（数据）。两者必须同时满足：

- 权限码来自 `role_permissions`，如 `device:write`；角色权限映射见 `DATA_MODEL.md` §3.6。
- 租户范围来自 `tenant_members`；`is_platform_admin=true` 的用户跨租户时仍需显式权限码。
- `tenant_id` 出现在路径中时，**必须校验它属于当前用户可访问集合**；出现在请求体中的 `tenantId` 一律忽略或拒绝。

### 1.7 Cookie 与 CSRF（`DEC-007`）

| 凭证 | 传输方式 | 前端存储 | 说明 |
|---|---|---|---|
| Access Token | `Authorization: Bearer` 请求头 | **内存**（不落 localStorage） | 15 分钟；不进 Cookie，因此**不受 CSRF 影响** |
| Refresh Token | `HttpOnly` Cookie，`Path=/api/v1/auth` | JS 不可读 | 7 天；只用于 `/auth/refresh` 与 `/auth/logout` |
| CSRF Token | 非 HttpOnly Cookie `csrf_token` | 前端读取后放入请求头 | 双提交校验 |

**规则**：

1. Cookie 认证的两个接口（`/auth/refresh`、`/auth/logout`）必须同时通过：`Origin`（缺失时用 `Referer`）与配置允许来源匹配 + 请求头 `X-CSRF-Token` 与 `csrf_token` Cookie 值一致。任一失败返回 `403 CSRF_TOKEN_INVALID`。
2. 其余 `/api/v1` 接口不接受 Cookie 作为身份来源，只认 `Authorization` 头——避免"顺便支持 Cookie"引入新的 CSRF 面。
3. 生产环境 Cookie 必须带 `Secure`；本地 HTTP 开发通过配置关闭，**不得把开发配置带进生产**（见 `deploy/README.md`）。
4. 登录/刷新响应必须显式设置 `Cache-Control: no-store`，防止中间层缓存带 Set-Cookie 的响应。

---

## 2. 身份、认证与访问 `/api/v1`

> 实现范围由 `DEC-008` 定：V1 做基础 IAM（用户、角色、权限、成员关系），不做自定义权限表达式。
> 令牌与 Cookie 机制见 `ARCHITECTURE.md` §9.1–9.2 与本文 §1.7。

### 2.1 认证端点

| 方法 | 路径 | 认证方式 | 权限 | 说明 |
|---|---|---|---|---|
| POST | `/auth/login` | 匿名 | — | 校验密码，返回 access + 下发 refresh/csrf Cookie |
| POST | `/auth/refresh` | Refresh Cookie + CSRF | — | 轮转 refresh，返回新 access |
| POST | `/auth/logout` | Refresh Cookie + CSRF | — | 撤销当前 refresh token |
| GET | `/auth/me` | Bearer | 已认证 | 当前用户、角色、可访问租户、权限集合 |
| POST | `/auth/change-password` | Bearer | 已认证 | 修改自己的密码（需旧密码），撤销全部 refresh |
| POST | `/auth/logout-all` | Bearer | 已认证 | 撤销本人全部 refresh（"退出所有设备"） |

### 2.2 `POST /auth/login`

```json
{ "username": "engineer01", "password": "********" }
```

响应 200（**响应体不含 refresh token**）：

```json
{
  "data": {
    "accessToken": "eyJ...",
    "tokenType": "Bearer",
    "expiresIn": 900,
    "user": {
      "id": "uuid",
      "username": "engineer01",
      "displayName": "张工",
      "isPlatformAdmin": false,
      "platformRoles": [],
      "tenants": [{ "id": "uuid", "name": "某制造业企业", "role": "delivery_engineer" }]
    }
  },
  "meta": { "requestId": "uuid" }
}
```

响应头（必须）：

```
Set-Cookie: refresh_token=<opaque>; HttpOnly; Path=/api/v1/auth; Max-Age=604800; SameSite=Lax; Secure
Set-Cookie: csrf_token=<random>; Path=/; Max-Age=604800; SameSite=Lax; Secure
Cache-Control: no-store
```

- `Secure` 由配置控制（生产开启，本地 HTTP 开发关闭）。
- 错误：`AUTH_INVALID_CREDENTIALS`（401，统一话术，不区分用户不存在与密码错误）、`ACCOUNT_LOCKED`（403）、`RATE_LIMITED`（429，按 IP + 用户名双维度限流）。
- 审计：成功与失败都写 `auth.login`，失败记录不含密码。

### 2.3 `POST /auth/refresh`

请求：无请求体，凭 `refresh_token` Cookie + `X-CSRF-Token` 头。

响应 200：

```json
{ "data": { "accessToken": "eyJ...", "tokenType": "Bearer", "expiresIn": 900 }, "meta": { "requestId": "uuid" } }
```

同时 `Set-Cookie` 下发**新的** refresh（旧 refresh 已置 `rotated`）。

失败语义（必须区分，否则前端无法判断"该重试还是该重登"）：

| 情况 | code | 前端动作 |
|---|---|---|
| Cookie 缺失/格式错/查无记录 | `REFRESH_TOKEN_INVALID` | 跳登录页 |
| 已过期 | `REFRESH_TOKEN_EXPIRED` | 跳登录页 |
| 已登出/改密/用户禁用导致撤销 | `REFRESH_TOKEN_REVOKED` | 跳登录页 |
| **已被轮转的旧 token 再次使用（重放）** | `REFRESH_TOKEN_REUSED` | 跳登录页 + 提示"会话异常，请重新登录" |
| CSRF/Origin 失败 | `CSRF_TOKEN_INVALID` | 提示并刷新页面（可能跨站配置问题） |

`REFRESH_TOKEN_REUSED` 必须同时：吊销该 `family_id` 全部 token、写 `audit_logs`（`auth.refresh_replay`）、记录 `ip_address` 与 `user_agent`。

**服务端不设宽限窗口**（`DEC-010`）：旧 token 在轮转成功的那一刻就失效，紧邻的第二次使用同样触发 `REUSED`。这条契约把并发责任明确交给客户端——调用方必须保证同一份 Cookie 不会被两个请求同时使用（浏览器侧的同标签单飞与跨标签互斥见 [ADR-001](adr/ADR-001-refresh-single-flight.md)）。

对客户端的强制要求（违反会导致整族吊销）：

1. 同一时刻只允许一个 `/auth/refresh` 在飞（同标签用 Promise 单飞，跨标签用 Web Locks）。
2. 收到 `REFRESH_TOKEN_REUSED` **不得重试**，直接清空前端会话并跳转登录页。
3. 刷新成功后重放原请求**至多一次**；重放仍 401 则登出，不允许循环刷新。

### 2.4 `POST /auth/logout`

- 有 refresh Cookie → 撤销该条（`revoked_reason='logout'`），并清除两个 Cookie。
- 无 Cookie 但带 Bearer → 仍返回 204（幂等），不报错。
- 响应：`204 No Content`。**不返回"已登出"以外的信息**，避免泄露 token 是否存在。

### 2.5 `GET /auth/me` 响应要点

```json
{
  "data": {
    "id": "uuid", "username": "engineer01", "displayName": "张工",
    "isPlatformAdmin": false,
    "platformRoles": [],
    "permissions": ["tenant:read", "device:read", "device:write", "template:publish"],
    "tenants": [{ "id": "uuid", "name": "某制造业企业", "role": "delivery_engineer", "permissions": ["...该租户内生效的权限..."] }]
  }
}
```

- `permissions` 是**当前用户跨租户的权限并集**，只用于 UI 渲染；实际判定时按租户重新计算（同一用户在 A 租户是 delivery_engineer、在 B 是 customer_viewer）。
- 前端不得用这个并集做数据过滤，租户范围以 `tenants` 列表为准。

### 2.6 用户管理（`DEC-008`）

| 方法 | 路径 | 权限码 | 说明 |
|---|---|---|---|
| GET | `/users` | `user:read` | 列表（平台管理员看全部；租户管理员只看本租户成员） |
| POST | `/users` | `user:write` | 创建用户 |
| GET | `/users/{userId}` | `user:read` | 详情（不含密码哈希、不含 token 信息） |
| PATCH | `/users/{userId}` | `user:write` | 改 displayName / email |
| POST | `/users/{userId}/disable` | `user:write` | 禁用：撤销全部 refresh、写审计 |
| POST | `/users/{userId}/enable` | `user:write` | 启用 |
| POST | `/users/{userId}/reset-password` | `user:write` | 管理员重置密码：撤销全部 refresh、写审计、强制下次登录改密 |
| PUT | `/users/{userId}/platform-roles` | `user:write` + 平台级 | 授予/收回 `platform_admin`（同步 `is_platform_admin`） |

规则：

- 创建用户：`username` 全局唯一（冲突 `409 CONFLICT`）；密码必须满足最小长度与复杂度，服务端不返回初始密码明文以外的任何信息，且初始密码只在创建响应中出现一次。
- **不能禁用自己**，也不能移除最后一个 `platform_admin`（否则平台失去管理入口，返回 `409 LAST_ADMIN_PROTECTED`）。
- 禁用/重置密码后，该用户所有 refresh token 立即 `revoked`，但已签发的 access token 仍可用至多 15 分钟（`DEC-006` 的已知限制）。
- 用户创建后**默认不属于任何租户**，需通过成员关系授权。

### 2.7 角色与租户成员

| 方法 | 路径 | 权限码 | 说明 |
|---|---|---|---|
| GET | `/roles` | `role:read` | 角色列表（5 个预置角色，含 `isSystem` 与权限摘要） |
| GET | `/roles/{roleId}/permissions` | `role:read` | 角色的权限码清单 |
| GET | `/tenants/{tenantId}/members` | `member:read` | 租户成员列表（含角色） |
| POST | `/tenants/{tenantId}/members` | `member:write` | 添加成员：`{ "userId": "uuid", "roleCode": "delivery_engineer" }` |
| PATCH | `/tenants/{tenantId}/members/{memberId}` | `member:write` | 改成员角色 |
| DELETE | `/tenants/{tenantId}/members/{memberId}` | `member:write` | 移除成员（软删，保留审计） |

规则：

- V1 **不支持自定义角色**（`DEC-009`）；`POST /roles` 与 `PUT /roles/{id}/permissions` 在 V1 返回 `400 INVALID_STATE_TRANSITION`，若后续开放必须先在文档给出决策记录。
- `roleCode` 必须是 `scope='tenant'` 的角色；把 `platform_admin` 塞进成员关系一律 `VALIDATION_ERROR`。
- 添加成员时若用户不存在或已被禁用 → `VALIDATION_ERROR` / `ACCOUNT_LOCKED`。
- 成员关系变更写审计（`member.add` / `member.update` / `member.remove`，含 from/to 角色）。

---

## 3. 租户 `/api/v1/tenants`

| 方法 | 路径 | 权限码 | 租户范围 | 说明 |
|---|---|---|---|---|
| POST | `/tenants` | `tenant:write` | 平台级 | 创建客户租户 |
| GET | `/tenants` | `tenant:read` | 自身可见集合 | 列表；平台管理员可见全部 |
| GET | `/tenants/{tenantId}` | `tenant:read` | 该租户 | 详情（含设备数、事件量摘要） |
| PATCH | `/tenants/{tenantId}` | `tenant:write` | 该租户 | 修改名称/联系方式/时区 |
| POST | `/tenants/{tenantId}/disable` | `tenant:write` | 该租户 | 停用（不删数据），需二次确认参数 `confirm=true` |

创建请求：

```json
{ "code": "factory-a", "name": "某制造业企业", "contactName": "李经理", "contactEmail": "li@example.com", "timezone": "Asia/Shanghai" }
```

- `code` 全局唯一，冲突返回 `409 CONFLICT`。
- 停用后：该租户的接入端点拒收（`409 DEVICE_DISABLED` 语义扩展为租户停用），已有数据仍可查询。
- 停用/归档必须写审计（含原因 `reason`）。
- 租户成员（谁能访问本租户、以什么角色）的接口在 §2.7；创建租户不会自动产生成员关系，需显式添加。

---

## 4. 设备与接入 `/api/v1`

| 方法 | 路径 | 权限码 | 说明 |
|---|---|---|---|
| POST | `/tenants/{tenantId}/devices` | `device:write` | 在租户下登记设备 |
| GET | `/tenants/{tenantId}/devices` | `device:read` | 列表（支持 `status`、`deviceType`、`keyword` 过滤） |
| GET | `/devices/{deviceId}` | `device:read` | 详情 |
| PATCH | `/devices/{deviceId}` | `device:write` | 修改名称/型号/来源白名单 |
| POST | `/devices/{deviceId}/enable` | `device:write` | 启用 |
| POST | `/devices/{deviceId}/disable` | `device:write` | 停用（不删数据） |
| GET | `/devices/{deviceId}/health` | `device:read` | 健康视图：最近接收时间、近 1h/24h 接收量、解析成功率、隔离率 |
| GET | `/devices/{deviceId}/endpoints` | `device:read` | 接入端点列表 |
| PUT | `/devices/{deviceId}/ingestion` | `ingestion:write` | 写入接入配置（开关、限流、批量） |

创建请求：

```json
{
  "name": "factory-fw-01",
  "deviceType": "firewall",
  "vendor": "Hillstone",
  "product": "SG-6000",
  "model": "E3960",
  "firmware": "5.5R3",
  "sourceIpAllowlist": ["10.20.1.1"]
}
```

创建响应要点：返回 `id`、`status`（默认 `disabled`）、`ingestion.enabled=false`。**新设备默认关闭接入**，必须显式启用，避免误收无主数据。

`GET /devices/{deviceId}/health` 响应：

```json
{
  "data": {
    "deviceId": "uuid",
    "deviceStatus": "enabled",
    "lastSeenAt": "2026-12-08T07:29:12Z",
    "received": { "last1h": 12480, "last24h": 302911 },
    "parse": { "successRate": 0.987, "sampleSize": 12480, "window": "1h" },
    "quarantine": { "count": 162, "rate": 0.013, "window": "1h" },
    "delivery": { "successRate": 0.999, "window": "1h" }
  }
}
```

> 三个 status 分开给：`deviceStatus`（在线/启用）、`parse`（处理质量）、`delivery`（投递质量）。**不允许合并成一个 `status`。**

### 4.1 接入端点管理

V1 端点随设备创建时一并生成（syslog 端口由平台分配或显式指定）。独立端点 CRUD 接口是否需要，见 `OPEN-001` 定稿后再补本节；当前不提供独立的 `POST /endpoints`。

---

## 5. 解析模板 `/api/v1/parser-templates`

| 方法 | 路径 | 权限码 | 说明 |
|---|---|---|---|
| POST | `/parser-templates` | `template:write` | 创建模板（主记录 + 首个 draft 版本） |
| GET | `/parser-templates` | `template:read` | 列表（`vendor`/`parserType`/`status` 过滤；含平台级公共模板） |
| GET | `/parser-templates/{templateId}` | `template:read` | 详情 + 版本列表（含各版本状态与发布人） |
| GET | `/parser-templates/{templateId}/versions/{version}` | `template:read` | 单个版本完整配置 |
| POST | `/parser-templates/{templateId}/versions` | `template:write` | 基于某版本创建新 draft |
| POST | `/parser-templates/{templateId}/versions/{version}/test` | `template:test` | 用样例日志试解析（不落库、不改状态） |
| POST | `/parser-templates/{templateId}/versions/{version}/publish` | `template:publish` | 发布，版本状态→`published`，旧版本→`superseded` |
| POST | `/devices/{deviceId}/parser-binding` | `template:bind` | 绑定设备到指定模板版本 |
| POST | `/devices/{deviceId}/parser-binding/rollback` | `template:bind` | 将绑定回退到历史版本（不修改历史版本内容） |

### 5.1 版本测试（最重要的一个接口）

请求：

```json
{
  "sampleLog": "src_ip=192.168.1.10 dst_ip=10.20.0.20 dst_port=443 action=deny",
  "overrideConfig": null
}
```

响应 200（**注意：解析失败也是 200，因为这是一次"试解析"而不是"处理失败"**）：

```json
{
  "data": {
    "ok": false,
    "stage": "validate",
    "parsedFields": { "src_ip": "192.168.1.10", "dst_ip": "10.20.0.20", "dst_port": "443", "action": "deny" },
    "mappedEvent": { "source": { "ip": "192.168.1.10" }, "destination": { "port": 443 } },
    "validationErrors": [
      { "field": "event_type", "code": "MAP_REQUIRED_MISSING", "message": "必填字段 event_type 未映射" }
    ],
    "errorCode": "MAP_REQUIRED_MISSING",
    "durationMs": 4
  }
}
```

规则：`overrideConfig` 允许在未保存的配置上试解析（编辑即测）；测试**不写数据库、不产生事件**；返回必须同时给出「原始输入 → 解析字段 → 映射结果 → 校验错误」四段，否则前端无法定位问题。

### 5.2 绑定与回滚

```json
POST /devices/{deviceId}/parser-binding
{ "templateId": "uuid", "version": 3, "effectiveNote": "客户现场验证通过" }
```

- 只能绑定 `published` 版本，否则 `409 INVALID_STATE_TRANSITION`。
- 绑定变更写审计（`device.parser_bind` / `device.parser_rollback`），记录 from/to 版本。
- 回滚请求体：`{ "targetVersion": 2, "reason": "解析后字段异常" }`。

---

## 6. 事件查询 `/api/v1`

| 方法 | 路径 | 权限码 | 说明 |
|---|---|---|---|
| GET | `/raw-events` | `event:read` | 原始日志列表（正文默认截断展示） |
| GET | `/raw-events/{rawEventId}` | `event:read` | 原始日志详情（含完整正文、处理状态、关联事件） |
| GET | `/events` | `event:read` | 标准事件列表 |
| GET | `/events/{eventId}` | `event:read` | 事件详情（含 rawEventId、模板版本、投递记录） |
| GET | `/quarantined-events` | `event:read` | 隔离列表（`errorCode`、`deviceId`、时间过滤） |
| GET | `/quarantined-events/{id}` | `event:read` | 隔离详情（含原始日志片段与错误定位） |

通用查询参数：

| 参数 | 说明 |
|---|---|
| `tenantId` | **必填**（或由路径派生）；必须是用户可访问租户 |
| `deviceId` | 可选 |
| `from` / `to` | 时间范围，事件时间维度（标准事件用 `event_time`，原始用 `received_at`） |
| `status` | 按状态过滤（取值见 `DATA_MODEL.md` §11） |
| `keyword` | 仅对 `message` / `raw_message` 做全文/前缀匹配，需说明是否为 ILIKE（性能有限） |
| `page` / `pageSize` | 见 1.4 |

规则：

- 列表接口**不返回完整 `raw_message`**（超过 512 字符截断，返回 `truncated: true`），详情才返回全文；避免一次拉取大量日志正文。
- 任何查询都必须带租户条件；无 `tenantId` 的跨租户查询仅平台管理员 + `event:read:all` 权限可用。
- 时间跨度超限、`pageSize` 超限一律 400，不静默裁剪。

---

## 7. 下游转发 `/api/v1`

| 方法 | 路径 | 权限码 | 说明 |
|---|---|---|---|
| POST | `/destinations` | `destination:write` | 创建目标（凭证加密） |
| GET | `/destinations` | `destination:read` | 列表（**不返回凭证**，只返回 `secretConfigured: true/false`） |
| GET | `/destinations/{destinationId}` | `destination:read` | 详情 |
| PATCH | `/destinations/{destinationId}` | `destination:write` | 修改（`secret` 传空表示不变） |
| POST | `/destinations/{destinationId}/test` | `destination:write` | 连通性测试（发一条测试事件或握手） |
| GET | `/deliveries` | `delivery:read` | 投递记录列表（按 `status`/`destinationId`/时间过滤） |
| POST | `/deliveries/{deliveryId}/retry` | `delivery:retry` | 手动重试（仅 `dead_letter` 或 `retrying`→立即重试） |

创建请求：

```json
{
  "name": "客户 SIEM",
  "type": "http",
  "format": "json",
  "config": { "url": "https://siem.customer.local:8443/ingest", "timeoutMs": 5000, "headers": { "X-Source": "secdata-hub" } },
  "secret": "Bearer ********",
  "maxAttempts": 5,
  "backoffBaseMs": 1000,
  "backoffMaxMs": 300000
}
```

规则：

- `secret` 只写不读。响应永不包含明文或密文，只含 `secretConfigured` 与 `secretFingerprint`。
- 连通性测试超时上限 10s，超时返回 `504 UPSTREAM_TIMEOUT`；结果不写入投递记录（区分"测试"与"真实投递"）。
- 手动重试：写入审计（`delivery.retry`，含操作人、deliveryId、原状态）；对 `delivered` 记录重试返回 `409 INVALID_STATE_TRANSITION`（防重复投递到下游）。

`GET /deliveries` 响应要点：按 `(eventId, destinationId)` 维度，含 `attempts`、`lastErrorCode`、`nextAttemptAt`、`lastHttpStatus`，并附 `attemptsDetail`（阶段 6 若实现 `delivery_attempts` 则返回数组）。

---

## 8. 指标、审计与报告 `/api/v1`

| 方法 | 路径 | 权限码 | 说明 |
|---|---|---|---|
| GET | `/metrics/overview` | `metrics:read` | 概览：租户数、设备数、24h 接收量、解析成功率、隔离率、投递成功率 |
| GET | `/metrics/ingestion` | `metrics:read` | 接收量时间序列（按协议/设备） |
| GET | `/metrics/processing` | `metrics:read` | 处理量、成功率、延迟分位数、积压与 Pending |
| GET | `/metrics/delivery` | `metrics:read` | 投递成功率、重试数、死信数（按目标） |
| GET | `/audit-logs` | `audit:read` | 审计查询（`tenantId`/`actorId`/`action`/时间；只读） |
| POST | `/reports/acceptance` | `report:create` | 生成接入验收报告（异步任务返回 `reportId`） |
| GET | `/reports/{reportId}` | `report:read` | 报告内容 / 生成状态 / 下载链接 |

指标接口通用要求（对应 `ARCHITECTURE.md` 8.3）：

- 必须显式带 `from`/`to`/`tenantId`；响应内回显 `window` 与 `caliber`（口径说明字符串），例如 `"caliber": "success/(normalized+quarantined), window=1h"`。
- 分母为 0 时返回 `null` 而非 `0`，避免"0% 成功率"的误读。
- 不允许返回硬编码或示例数据；数据不足时返回 `"insufficientData": true`。

---

## 9. 运维接口（无版本前缀，不经 `/api/v1`）

| 方法 | 路径 | 认证 | 说明 |
|---|---|---|---|
| GET | `/healthz` | 无 | 进程存活（不查依赖） |
| GET | `/readyz` | 无 | 就绪：PG + Redis 连通，返回依赖状态明细 |
| GET | `/metrics` | 无（仅内网） | Prometheus 文本格式 |
| POST | `/ingest/{pathToken}` | 路径 token | Collector 的 HTTP Webhook 接入（**在 collector 进程，不在 backend**） |

### 9.1 `POST /ingest/{pathToken}`

- 请求体：单条 JSON 或 NDJSON 数组（大小上限 = 该端点 `maxMessageBytes`）。
- `202 Accepted` 语义：**仅表示已持久化**，不代表已解析或已投递。这个语义必须在响应体里明确：

```json
{ "accepted": 3, "persisted": 3, "note": "accepted means persisted only; parsing and delivery are asynchronous" }
```

- 未知/停用 token → `404`（不泄露存在性）；超限 → `413`；超速率 → `429` + `Retry-After`。

---

## 10. 实现顺序与文档契约

| 端点组 | 计划阶段 | 本文档状态 |
|---|---|---|
| auth（login/refresh/logout/me/change-password/logout-all） | 1 | 草案待实现 |
| users / roles / tenant members | 1 | 草案待实现 |
| tenants | 1 | 草案待实现 |
| devices / endpoints / ingestion | 2 | 草案待实现 |
| parser-templates / binding | 4 | 草案待实现 |
| raw-events / events / quarantined-events | 3（原始）/ 4（事件）/ 5（隔离） | 草案待实现 |
| destinations / deliveries | 6 | 草案待实现 |
| metrics / audit / reports | 7 | 草案待实现 |
| ingest（collector） | 3 | 草案待实现 |

> 每实现一组端点：把本节对应行的状态改为「已实现（commit xxx）」，并在响应示例处补真实样例。**示例必须是真实响应，不能手写"看起来对"的 JSON。**

---

## 11. 待决事项

| ID | 问题 | 阻塞阶段 | 备选 |
|---|---|---|---|
| `OPEN-010` | 事件列表分页用 keyset 还是 offset | 3 | A. offset（简单，深页慢）；B. keyset `(event_time, id)`（稳定快，无法跳页） |

> `OPEN-003` `OPEN-009` `OPEN-011` 已于 2026-12-08 定稿，转为 `ARCHITECTURE.md` 的 `DEC-006` `DEC-007` `DEC-008` `DEC-009`，同时落地到本文 §1.7 与 §2。本文档不再保留这三项。

---

## 变更记录

| 日期 | 版本 | 变更 |
|---|---|---|
| 2026-12-08 | V1.2 | §2.3 补 `DEC-010` 服务端契约：轮转后旧 token 立即失效、**无宽限窗口**；`REFRESH_TOKEN_REUSED` 为终态不得重试；明确对客户端的单飞/互斥义务，链接 `adr/ADR-001` |
| 2026-12-08 | V1.1 | `OPEN-003/009/011` 定稿：§1.7 新增 Cookie 与 CSRF 约定；§2 重写为「身份、认证与访问」，登录不再在响应体返回 refresh token（改 HttpOnly Cookie），新增 refresh 五种失败语义、`/auth/change-password`、`/auth/logout-all`、用户管理 8 个端点、角色与租户成员 6 个端点；错误码表补 6 个认证/CSRF 码；待决仅剩 `OPEN-010` |
| 2026-12-08 | V1.0 | 首次建立：通用约定、错误码表、8 组管理端点、collector 接入端点、权限与租户范围标注、3 项待决 |
