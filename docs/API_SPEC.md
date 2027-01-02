# SecData Hub API 接口规范

> 文档版本：V1.37
> 文档状态：部分实现
> 最后更新：2027-01-02
> 上级索引：[INDEX.md](INDEX.md)　｜　架构依据：[ARCHITECTURE.md](ARCHITECTURE.md)　｜　数据结构：[DATA_MODEL.md](DATA_MODEL.md)

本文件是**对外契约**。接口行为一旦实现，本文件必须与代码一致；行为变更先改本文件并记录，再改代码。FastAPI 自动生成的 OpenAPI 是本文档的机械视图，**业务语义、错误码、权限要求以本文件为准**。

---

## 1. 通用约定

| 项 | 约定 |
|---|---|
| 基础路径 | `/api/v1`（运维探针除外） |
| 内容类型 | `application/json; charset=utf-8` |
| 认证 | `Authorization: Bearer <access_token>` |
| 追踪 | 应用响应头返回校验后采用的 `X-Request-Id`。服务端独立生成 `trace_id`，规则见下文 |
| 时间格式 | ISO 8601 + UTC，如 `2026-12-08T07:30:00Z`（存储与时区规则见 `DATA_MODEL.md`） |
| ID 格式 | 业务 ID 与追踪 ID 使用 UUID 字符串，客户端请求 ID 另按下文校验 |
| 命名 | 请求/响应字段 camelCase；数据库 snake_case；转换在 schema 层 |
| 字符集 | 所有文本 UTF-8。日志展示受 §6 的敏感数据限制 |

**请求标识（[DEC-018 / ADR-007](adr/ADR-007-safe-logging-and-errors.md)）**

- 客户端可以不带 `X-Request-Id`。仅接受单一值，总长 1–64 个 ASCII 字符，格式为标准带连字符的 UUID，或完整匹配 `req-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*`（如 `req-abc-123`）。只允许无业务含义的标识，禁止放入个人信息或凭证。
- 对到达应用的请求，合法值原样使用。即使两个请求头的值相同，也按重复处理。缺失、空白、重复、合并为逗号列表、超长、含控制字符或格式不符时重新生成 UUID，不截取、不记录原值。协议层先行拒绝的请求按入口安全规则处理，不保证有应用响应头。
- 应用为每次请求独立生成 UUID 作为 `trace_id`，不采信客户端提供的追踪值。同一 `X-Request-Id` 的两次请求使用不同的 `trace_id`。成功和失败均通过响应头返回有效的 `X-Request-Id`。管理 API 的 JSON 成功响应 `meta` 含 `requestId` 与 `traceId`，错误响应 `meta` 只含 `requestId`，与响应头一致。204、文件、探针、指标和 §9.1 接入保留各自的响应格式，不额外包裹 `meta`。

### 1.1 成功响应

```json
{
  "data": { "...": "..." },
  "meta": { "requestId": "req-abc-123", "traceId": "bcdf2a58-2693-4cf0-a650-8ce21a6d30a4" }
}
```

页码列表响应示意（如设备列表）。事件类列表的 `page` 结构见[事件游标契约](#事件游标契约)。

```json
{
  "data": [ { "...": "..." } ],
  "page": { "page": 1, "pageSize": 50, "total": 128, "totalPages": 3 },
  "meta": { "requestId": "req-abc-123", "traceId": "bcdf2a58-2693-4cf0-a650-8ce21a6d30a4" }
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
  "meta": { "requestId": "req-abc-123" }
}
```

规则：

- `code` 稳定可编程，`message` 面向人且可国际化，`details` 可选。
- **绝不返回数据库异常堆栈、SQL、内部路径、密钥、完整日志正文**。
- 错误只返回稳定错误码、安全说明、已知字段名、原因码和安全的请求 ID。过滤框架校验错误中的输入值、原始请求路径、查询串与异常上下文。不得回传密码、凭证、Cookie、上游响应或日志片段。
- 4xx 表示请求/权限/状态问题，5xx 表示服务端故障；不得用 200 包裹失败。
- 框架请求校验失败归入 400 `VALIDATION_ERROR`，422 留给已定义的业务不可处理情形。只从契约中选择字段名和原因码，省略未知键、原始位置、输入值、上下文、校验器原文及调试链接。响应模型校验失败属于服务端错误。
- 详情不能安全生成时去掉 `details`，保留已知状态码、错误码和通用说明。未知异常返回 500 `INTERNAL_ERROR`，服务端记录追踪 ID。依赖不可用按 503，契约明确的上游超时按 504。已开始发送的响应中断时不能拼接第二个错误体。
- 当前可返回的参数详情仅限请求体顶层 `deviceType` 的枚举取值错误，使用上例的固定字段名、原因码与说明，最多一条。其他位置、未知字段或过滤异常采用下方通用 400，不附带原始输入。此规则不新增设备路由。

**管理 API 通用错误示例**　没有已登记且可安全披露的字段时省略 `details`。请求参数或请求体校验失败返回 HTTP 400。

```json
{
  "error": { "code": "VALIDATION_ERROR", "message": "请求参数不符合要求" },
  "meta": { "requestId": "req-abc-123" }
}
```

未知异常或响应模型校验失败返回 HTTP 500。客户端用 `meta.requestId` 报告问题，服务端尝试记录请求编号与独立追踪编号。[日志输出失败](TEST_PLAN.md#日志输出验证)时记录可能丢失，响应状态、错误码与请求编号保持不变。

上述响应适用于已进入 HTTP 处理的请求。[进程启动失败](TEST_PLAN.md#独立进程启停验证)时应用尚未接收请求，不生成 API 错误体或请求编号。

[HTTP 输出验证](TEST_PLAN.md#http-输出验证)中，协议解析失败先于应用入口，可能没有请求编号。响应头发出后即使正文中断，也不会再发送第二份 500 错误体。客户端应检查正文是否接收完整。

```json
{
  "error": { "code": "INTERNAL_ERROR", "message": "服务内部错误，请稍后重试" },
  "meta": { "requestId": "req-abc-123" }
}
```

管理 API 依赖不可用的 503 示例（探针另见 §9）。

```json
{
  "error": { "code": "DEPENDENCY_UNAVAILABLE", "message": "服务暂时不可用，请稍后重试" },
  "meta": { "requestId": "req-abc-123" }
}
```

### 1.3 错误码表

| HTTP | code | 含义 |
|---|---|---|
| 400 | `VALIDATION_ERROR` | 参数校验失败 |
| 400 | `INVALID_STATE_TRANSITION` | 当前状态不允许该操作（如对已发布版本再发布） |
| 401 | `AUTH_REQUIRED` | 未携带 Token |
| 401 | `AUTH_INVALID_CREDENTIALS` | 用户名或密码错误 |
| 401 | `AUTH_TOKEN_EXPIRED` | 普通 access 过期可刷新，受限会话过期须重新登录 |
| 401 | `AUTH_TOKEN_REVOKED` | 账户不可用、用途或认证版本无效。清理会话，不刷新 |
| 401 | `REFRESH_TOKEN_INVALID` | Cookie 缺失、格式非法或查无记录 |
| 401 | `REFRESH_TOKEN_EXPIRED` | Refresh Token 已过期，需重新登录 |
| 401 | `REFRESH_TOKEN_REVOKED` | Refresh Token 已登出/改密/被撤销 |
| 401 | `REFRESH_TOKEN_REUSED` | **检测到重放**：该家族已全部吊销，强制重新登录并触发安全告警 |
| 403 | `CSRF_TOKEN_INVALID` | Cookie 认证接口缺少或错配 CSRF token / Origin 不匹配 |
| 403 | `AUTHZ_FORBIDDEN` | 有身份但无该操作权限 |
| 403 | `TENANT_SCOPE_DENIED` | 无权访问该租户（跨租户访问） |
| 403 | `ACCOUNT_LOCKED` | 账户锁定或已禁用 |
| 403 | `PASSWORD_CHANGE_REQUIRED` | 受限登录尚未完成本人改密，禁止访问业务接口 |
| 404 | `RESOURCE_NOT_FOUND` | 资源不存在**或无权可见**（不泄露存在性） |
| 409 | `CONFLICT` | 唯一约束冲突 / 并发更新冲突 / 许可端口已占用或耗尽 |
| 409 | `INVALID_STATE_TRANSITION` | 已存在资源的状态冲突，适用于绑定未发布版本和 §7 的投递重试冲突。其他状态校验沿用各端点的 400 |
| 409 | `DEVICE_DISABLED` | 接入被拒，有效端点的设备或租户不可接入，或接入总开关关闭 |
| 409 | `LAST_ADMIN_PROTECTED` | 禁止禁用或降级最后一名可用平台管理员 |
| 413 | `PAYLOAD_TOO_LARGE` | 请求体超限 |
| 422 | `UNPROCESSABLE_ENTITY` | 语义正确但业务上不可处理 |
| 429 | `RATE_LIMITED` | 超过速率限制，响应含 `Retry-After` |
| 500 | `INTERNAL_ERROR` | 未预期错误，服务端按 `trace_id` 定位 |
| 503 | `DEPENDENCY_UNAVAILABLE` | 所需存储、服务或必需审计不可用 |
| 504 | `UPSTREAM_TIMEOUT` | 依赖超时（如下游连通性测试） |

### 1.4 分页与查询限制

| 场景 | 方式 | 默认 | 上限 |
|---|---|---|---|
| 配置类列表（用户/租户/设备/模板/目标） | `page` + `pageSize` | 20 | 100 |
| 事件类列表（原始、标准、隔离、投递） | 固定时间范围 + `before` 游标，首页省略 | `pageSize=50` | 200 |
| 事件列表时间范围 | `from` / `to`（ISO 8601 UTC） | 最近 24 小时 | 单次跨度 ≤ 31 天 |

超过上限必须返回 `400 VALIDATION_ERROR`，**不允许静默截断**（静默截断会让人误判数据完整性）。

#### 事件游标契约

[DEC-026](ARCHITECTURE.md#事件列表分页) 适用于以下四个列表。其他按页码查询的接口继续返回总数。事件列表不接受 `page`、`offset` 或自定义排序。`pageSize` 为 1 至 200 的整数，省略取 50。

| 接口 | 时间范围与第一排序列（降序） | 同一时间的次序 | 范围 |
|---|---|---|---|
| `GET /raw-events` | `received_at` 接收时间 | 原始记录 ID 降序 | §6 |
| `GET /events` | `event_time` 事件时间 | 标准事件 ID 降序 | §6 |
| `GET /quarantined-events` | `failed_at` 隔离失败时间 | 隔离记录 ID 降序 | §6 |
| `GET /deliveries` | `created_at` 投递记录创建时间 | 投递记录 ID 降序 | §7 仅单租户 |

1. **首页。** 不传 `before`。`from` 和 `to` 必须成对提供或一起省略。省略时服务端取一次当前 UTC 时间为上界，下界往前 24 小时。区间 `[from,to)` 包含起点、排除终点，跨度须为正且不超过 31 天。时间精度最多微秒。
2. **响应。** 保留 `data` 数组和 `meta`。`page` 只含 `pageSize`、`from`、`to`、`hasMore` 和 `nextBefore`。两项时间回显实际窗口。存在下一条可见记录时，`hasMore=true`，`nextBefore` 指向本页最后一条返回记录。末页和空页均返回 `hasMore=false`、`nextBefore=null`。不返回页码、`total` 或 `totalPages`。单个事件的 `deliverySummary.total` 仍按 §6 返回。
3. **续页。** 原样带回窗口、范围、筛选条件和相同的有效 `pageSize`，把 `nextBefore` 作为 `before`。带游标却不传完整窗口返回 400。换条件从首页开始。上一页由客户端重放上一次请求的边界，回到首页时也沿用已确定的窗口。主动刷新才重新计算相对时间。
4. **错误。** 参数缺失、重复、越界或混用分页方式返回 400 `VALIDATION_ERROR`。每页按 §1.6 独立认证、授权和审计。范围与权限拒绝沿用原错误码。对有权查询的目标，游标为空、超过 1024 个 ASCII 字符、非规范编码、过期、验签失败或上下文不匹配，统一返回 400 `VALIDATION_ERROR`，安全字段为 `before`，不回显值或细分原因。服务端签名密钥不可用返回 503 `DEPENDENCY_UNAVAILABLE`。查询超时返回 504 `UPSTREAM_TIMEOUT`，不得伪造末页。
5. **一致性。** 每页按当次可见数据查询，固定窗口不冻结数据。已越过位置的迟到日志须刷新才能看到。后续结果可能随删除、状态变化和预览到期而变化。

**请求示意（未实现）**　首页 `GET /raw-events?tenantId=<uuid>&pageSize=2`。续页 `GET /raw-events?tenantId=<uuid>&pageSize=2&from=<page.from>&to=<page.to>&before=<page.nextBefore>`。尖括号代表待替换值，使用查询参数编码，禁止把实际请求串写入日志。

### 1.5 并发与幂等

- 可并发修改的资源返回 `version`（整数乐观锁）；`PATCH` 可带 `If-Match: <version>`，不匹配返回 `409 CONFLICT`。
- 创建类接口可选支持 `Idempotency-Key` 请求头（阶段 2 起对设备/目标创建启用）。
- `POST /deliveries/{deliveryId}/retry` 必须按[手动重试契约](#手动重试契约)提交版本。重复请求不能反复授予发送资格，每次调用都记录审计。
- [设备绑定与回滚](#绑定与回滚契约)用 `expectedBindingId` 校验当前记录。请求中的 `version` 表示模板版本。
- [版本发布](#模板发布契约)用 `expectedVersionId` 和 `expectedPublishedVersion` 核对用户确认的草稿及当时的当前发布版。路径中的 `version` 指要发布的草稿。

### 1.6 权限模型

[DEC-014 / ADR-003](adr/ADR-003-tenant-authorization-context.md) 适用于下列端点表。§2.6 至 §8 统一使用 Bearer，必须同时满足[权限矩阵](DATA_MODEL.md) §3.6 和表中范围。§2.1 与 §9 使用各自注明的认证方式。

| 范围 | 目标如何确定 | 可见边界 |
|---|---|---|
| 本人 | 凭据对应的用户或会话 | 不接收其他用户或租户作为目标 |
| 平台 | 有效 `platform_admin` 角色与对应平台权限 | 仅标明的平台操作。`isPlatformAdmin` 标记不能单独授权 |
| 可见集合 | 服务端列举有读取权的租户 | 按当前成员关系过滤。平台读取全部须有平台授权并审计 |
| 路径 | `/tenants/{tenantId}/…` 中的目标 | 先校验目标租户，再核对成员、设备等子资源确属该租户 |
| 查询 | 必填一个 `?tenantId=<uuid>` | 列表、创建、指标等只作用于该租户。明确列出的例外见各节 |
| 资源 | 在授权集合内按资源 ID 定位 | 按实际归属重新判权。子版本、详情关联、过滤条件、统计与导出都受相同范围限制 |

[首批后端上下文](TEST_PLAN.md#请求级授权上下文验证)覆盖 §2.6 用户列表、§2.7 修改成员和 §3 租户详情与修改。[权限依赖](TEST_PLAN.md#权限依赖与审计验证)已接进程内测试入口，[用户列表](TEST_PLAN.md#用户列表验证)已在进程内验证业务路由与分页，默认应用尚未启用。平台读取和修改成功先提交必需审计再返回。拒绝先记录核实到的范围，审计不可用或提交结果不明返回 503 DEPENDENCY_UNAVAILABLE，客户端不得自动重发修改。

**拒绝规则**　先认证，再校验参数和范围，最后检查目标内权限与业务状态。禁止默认首个租户或默认全量。

- 受保护的管理接口未认证返回 401，具体认证错误见 §1.3、§2。管理请求体出现用于声明归属的 `tenantId` 或 `tenant_id`、必填目标缺失、重复或混用来源、传入未声明的范围参数，均返回 400 `VALIDATION_ERROR`。作为解析样例的日志字段不参与授权。
- 显式指定无权租户返回 403 `TENANT_SCOPE_DENIED`。具体资源不存在或不在可见范围，包括路径下不匹配的子资源，统一返回 404 `RESOURCE_NOT_FOUND`。范围内缺权限、要求平台身份却不满足时返回 403 `AUTHZ_FORBIDDEN`。无成员且无平台权限的普通用户只能使用本人接口，访问其他受保护的管理接口返回 403 `AUTHZ_FORBIDDEN`。
- 对每个新请求重查有效成员关系与角色，移除成员、改角色提交后旧令牌不能保留原权限。授权存储不可用返回 503 `DEPENDENCY_UNAVAILABLE`。写入仅用后端验证后的 `tenant_id`。租户停用后按原权限只读历史，新增、修改、重试、生成及导出等操作返回 400 `INVALID_STATE_TRANSITION`，接入见 §9。
- 授权判定不得使用跨租户权限并集。平台管理员也须逐项持有操作权限并验证归属。除表内列出的集合和显式范围外，一次操作只针对一个租户。
- 设备登记时按路径授权，嵌套端点继承服务端核实的归属。禁用设备或关闭接入不释放端口。设备发来的日志按 §9.1 和[入站端点归属](ARCHITECTURE.md#414-入站端点归属)核验。

**审计列**　“必记”记录操作与结果，“按需”仅在命中通用审计条件时记录。平台跨租户访问（含列表、按 ID、跨租户尝试被拒）和导出均必记。按 [架构 §9.4](ARCHITECTURE.md) 记录操作者、动作、已验证范围、资源、结果及必要变更摘要。无单一归属的平台操作 `tenant_id=NULL`，在 `detail` 记录范围，禁止写入凭证或日志正文。探针和接入不套用用户审计。

### 1.7 Cookie 与 CSRF（`DEC-007`）

P1-04 已在服务内签发和验证 access，不写入 Cookie。[P1-05 首发服务](TEST_PLAN.md#刷新凭证首发验证)已为普通登录生成刷新凭证，[后端轮转与重放](TEST_PLAN.md#刷新轮转与重放验证)已用独立库验证。[请求适配器](TEST_PLAN.md#请求来源与双提交验证)已在独立库验证。尚未写入或清除浏览器 Cookie。下列义务在 HTTP 联调时验证。

[DEC-037](adr/ADR-004-sensitive-data-boundary.md#请求来源与双提交) 要求完整来源匹配 ALLOWED_ORIGINS。Origin 为空、null、重复或不匹配时不回退。仅在缺失时读取唯一的绝对 Referer，按来源完整匹配。为拒绝合并头，Referer 中原始逗号也不接受。CSRF 值使用独立的 32 字节随机数，无填充 URL 安全编码为 43 个字符。头与 Cookie 均须唯一且一致。重复认证 Cookie 或用逗号错误合并的 Cookie 不能通过双提交。

| 凭证 | 传输方式 | 前端存储 | 说明 |
|---|---|---|---|
| Access Token | `Authorization: Bearer` 请求头 | **内存**（不落 localStorage） | 15 分钟；不进 Cookie，因此**不受 CSRF 影响** |
| Refresh Token | `HttpOnly` Cookie，`Path=/api/v1/auth` | JS 不可读 | 7 天；只用于 `/auth/refresh` 与 `/auth/logout` |
| CSRF Token | 非 HttpOnly Cookie `csrf_token` | 前端读取后放入请求头 | 双提交校验 |

**规则**：

1. Cookie 认证的两个接口（`/auth/refresh`、`/auth/logout`）必须同时通过：`Origin`（缺失时用 `Referer`）与配置允许来源匹配 + 请求头 `X-CSRF-Token` 与 `csrf_token` Cookie 值一致。任一失败返回 `403 CSRF_TOKEN_INVALID`。
2. 匿名登录只验证登录凭据。其余受保护接口除上述两个 Cookie 接口外只接受 Bearer 认证。
3. 生产环境 Cookie 必须带 `Secure`；本地 HTTP 开发通过配置关闭，**不得把开发配置带进生产**（见 `deploy/README.md`）。
4. 登录/刷新响应必须显式设置 `Cache-Control: no-store`，防止中间层缓存带 Set-Cookie 的响应。

[DEC-015 / ADR-004](adr/ADR-004-sensitive-data-boundary.md) 限定签发渠道。仅登录、刷新成功响应的 `data.accessToken` 可携带 Access Token。Refresh Token 只随 `Set-Cookie` 下发，由浏览器自动携带。CSRF 值按上表传递。失败、业务响应、跳转 URL、审计与日志均不回显。普通登录和刷新成功同时换发独立随机的 refresh_token 与 csrf_token，两者 Max-Age 均为 604800 秒。前者 HttpOnly、Path=/api/v1/auth，后者可由前端读取、Path=/。两者均 SameSite=Lax，生产启用 Secure。退出和受限登录成功按各自原 Path 及域范围清除两者，Max-Age=0。失败不得续发。生产管理面与 Webhook 必须走 HTTPS。

[DEC-016 / ADR-005](adr/ADR-005-account-lifecycle-and-audit.md) 规定，受限登录只签发仅供改密流程使用的 Access Token，禁止签发 Refresh Token。本人改密使用 Bearer，成功后须清除两项 Cookie，不签发替代凭证。清空旧 Cookie 时用原 Path 并设置 `Max-Age=0`。签发与错误分支均须在相应事务完成后响应。

[DEC-021](DATA_MODEL.md#清理顺序) 只调整服务端历史记录的清理时间，不延长 Cookie 或凭证有效期。客户端不得根据保留策略延长会话。

---

## 2. 身份、认证与访问 `/api/v1`

> 实现范围由 `DEC-008` 定：V1 做基础 IAM（用户、角色、权限、成员关系），不做自定义权限表达式。
> 令牌与 Cookie 机制见 `ARCHITECTURE.md` §9.1–9.2 与本文 §1.7。

### 2.1 认证端点

| 方法 | 路径 | 认证方式 | 权限 | 范围 | 审计 | 说明 |
|---|---|---|---|---|---|---|
| POST | `/auth/login` | 匿名 | — | 本人 | 必记 | 普通登录发 access 与 refresh/csrf Cookie，受限登录见 §2.2 |
| POST | `/auth/refresh` | Refresh Cookie + CSRF | — | 本人 | 重放必记 | 轮转 refresh，返回新 access |
| POST | `/auth/logout` | 有 Cookie 时要求 Refresh Cookie + CSRF，无 Cookie 的 Bearer 退出见 §2.4 | — | 本人 | 必记 | 撤销当前 refresh 或退出受限会话 |
| GET | `/auth/me` | Bearer | 已认证 | 本人 | 按需 | 当前用户、角色、可访问租户、权限集合 |
| POST | `/auth/change-password` | Bearer | 已认证 | 本人 | 必记 | 验证旧密码、修改本人密码、使旧会话失效，见 §2.5 |
| POST | `/auth/logout-all` | Bearer | 已认证 | 本人 | 必记 | 撤销本人全部 refresh（"退出所有设备"） |

### 2.2 `POST /auth/login`

**实现进度**　[登录审计](TEST_PLAN.md#登录审计写入验证)已在服务层查库验证。[登录服务](TEST_PLAN.md#登录凭证与锁定验证)已验证普通与受限判定、锁定和撤销。凭证快照失效按统一错密拒绝，不增加新密码的错误次数。[访问令牌服务](TEST_PLAN.md#访问令牌验证)已验签名、有效期、用途、版本与受限动作。服务抛出固定错误码，HTTP 映射、限流、刷新与 Cookie 仍待联调。签验密钥配置错误按 503 处理。只有普通会话的 AUTH_TOKEN_EXPIRED 可触发刷新，受限会话到期须重新登录。

```json
{ "username": "engineer01", "password": "********" }
```

普通登录成功返回 200，响应体不含 Refresh Token。

```json
{
  "data": {
    "accessToken": "eyJ...",
    "tokenType": "Bearer",
    "expiresIn": 900,
    "mustChangePassword": false,
    "user": {
      "id": "uuid",
      "username": "engineer01",
      "displayName": "张工",
      "isPlatformAdmin": false,
      "platformRoles": [],
      "tenants": [{ "id": "uuid", "name": "某制造业企业", "role": "delivery_engineer" }]
    }
  },
  "meta": { "requestId": "req-abc-123", "traceId": "bcdf2a58-2693-4cf0-a650-8ce21a6d30a4" }
}
```

普通登录成功必须设置以下响应头。

```
Set-Cookie: refresh_token=<opaque>; HttpOnly; Path=/api/v1/auth; Max-Age=604800; SameSite=Lax; Secure
Set-Cookie: csrf_token=<random>; Path=/; Max-Age=604800; SameSite=Lax; Secure
Cache-Control: no-store
```

- `Secure` 由配置控制（生产开启，本地 HTTP 开发关闭）。
- 错误：`AUTH_INVALID_CREDENTIALS`（401，统一话术，不区分用户不存在与密码错误）、`ACCOUNT_LOCKED`（403）、`RATE_LIMITED`（429，按 IP + 用户名双维度限流）。
- 普通或受限登录密码验证成功即清零失败计数。对已存在且 active 的账户，第 1 至第 5 次连续密码错误都返回 401 `AUTH_INVALID_CREDENTIALS`。第 5 次在响应前完成锁定与撤销。锁定或禁用后登录返回 403 `ACCOUNT_LOCKED`。限流拒绝不计作密码错误。
- 登录成功与失败均写 `auth.login`，不暴露输入。必需审计失败返回 503 `DEPENDENCY_UNAVAILABLE`，不签发凭证。

**首次或重置后登录**　上述普通响应与 Cookie 示例只适用于 `mustChangePassword=false`。受限登录仍返回 200，以下仅示意字段结构。

```json
{
  "data": {
    "accessToken": "<受限令牌占位符>",
    "tokenType": "Bearer",
    "expiresIn": 900,
    "mustChangePassword": true,
    "user": { "id": "uuid", "username": "engineer01" }
  },
  "meta": { "requestId": "req-abc-123", "traceId": "bcdf2a58-2693-4cf0-a650-8ce21a6d30a4" }
}
```

- 登录时清除浏览器残留的 refresh 与 csrf Cookie，不创建新的刷新记录。受限令牌不含可用业务权限，仅允许 `GET /auth/me`、`POST /auth/change-password` 和 `POST /auth/logout`。直接请求其他 Bearer 接口（包括 `/auth/logout-all`）返回 403 `PASSWORD_CHANGE_REQUIRED`，不得执行写入。
- 后端逐请求校验令牌的签名、时效、`purpose`、`auth_version` 和当前账户状态。仅 `purpose=access` 且账户无需改密时才进入常规授权。`purpose=password_change` 必须与待改密标记一致。版本或用途不匹配、必要声明缺失、账户已禁用或锁定时返回 401 `AUTH_TOKEN_REVOKED`，不允许退回旧权限。

### 2.3 `POST /auth/refresh`

请求不带请求体，凭 `refresh_token` Cookie 和 §1.7 的双提交值。先检查来源和双提交，失败返回 403，不进入轮转或重放处置。两项通过后再区分刷新凭证缺失、无效或重放。

响应 200：

```json
{ "data": { "accessToken": "eyJ...", "tokenType": "Bearer", "expiresIn": 900 }, "meta": { "requestId": "req-abc-123", "traceId": "bcdf2a58-2693-4cf0-a650-8ce21a6d30a4" } }
```

同时按 §1.7 分别 `Set-Cookie` 续发新的 refresh 与 csrf（旧 refresh 已置 `rotated`）。下一次请求使用新的 CSRF 值。

失败语义（必须区分，否则前端无法判断"该重试还是该重登"）：

| 情况 | code | 前端动作 |
|---|---|---|
| Cookie 缺失/格式错/查无记录 | `REFRESH_TOKEN_INVALID` | 跳登录页 |
| 已过期且未被轮转或撤销 | `REFRESH_TOKEN_EXPIRED` | 跳登录页 |
| 已登出、改密、重置、锁定、禁用或被管理员撤销 | `REFRESH_TOKEN_REVOKED` | 清空会话，跳登录页 |
| **已被轮转的旧 token 再次使用（重放）** | `REFRESH_TOKEN_REUSED` | 跳登录页 + 提示"会话异常，请重新登录" |
| CSRF/Origin 失败 | `CSRF_TOKEN_INVALID` | 提示并刷新页面（可能跨站配置问题） |

`REFRESH_TOKEN_REUSED` 必须同时：吊销已核验的 `(user_id, family_id)` 下全部尚未撤销的 token 并保留轮转历史、写 `audit_logs`（`auth.refresh_replay`）、记录 `ip_address` 与 `user_agent`。按 [DEC-034](adr/ADR-005-account-lifecycle-and-audit.md#刷新重放审计) 使用可信连接 IP 与过滤后的 UA 类别。命中 rotated 即使已过期或全族均已撤销也须审计。确认提交后告警并返回重放拒绝。审计不可用或提交结果不明时返回 503 `DEPENDENCY_UNAVAILABLE`，客户端不得自动重试。

**服务端不设宽限窗口**（`DEC-010`）：旧 token 在轮转成功的那一刻就失效，紧邻的第二次使用同样触发 `REUSED`。这条契约把并发责任明确交给客户端——调用方必须保证同一份 Cookie 不会被两个请求同时使用（浏览器侧的同标签单飞与跨标签互斥见 [ADR-001](adr/ADR-001-refresh-single-flight.md)）。

刷新只能使用有效 Cookie，受限 Bearer 不参与刷新。不得给已锁定、禁用或待改密用户签发新会话。按 DATA_MODEL §3.4 先识别已轮转记录的重放，禁止覆盖 `rotated` 历史。授权状态无法核实返回 503。

**清理边界。** 在来源与 CSRF 校验通过后，已轮转的旧凭证即使自身过期仍按重放处理。整族最晚过期再满 7 天且已实际清理后，查无记录返回 401 `REFRESH_TOKEN_INVALID`。两者都须清空会话并重新登录，不自动重试。

对客户端的强制要求（违反会导致整族吊销）：

1. 同一时刻只允许一个 `/auth/refresh` 在飞（同标签用 Promise 单飞，跨标签用 Web Locks）。
2. 收到 `REFRESH_TOKEN_REUSED` **不得重试**，直接清空前端会话并跳转登录页。
3. 刷新成功后复核发起账号、登录代次与原租户，仅完全一致时重放原请求**至多一次**。重放仍 401 则登出。换号、迟到响应或身份无法确认时取消原请求。
4. 登录、刷新、退出共用同源互斥，锁内先复核共享完成标记。限时等待匹配结果，超时不得二次轮转。仅确认请求未发出可再试，结果未知须重新登录。详见 [DEC-033](adr/ADR-001-refresh-single-flight.md)。

### 2.4 `POST /auth/logout`

[后端服务](TEST_PLAN.md#登出撤销验证)已验，HTTP、来源检查、双提交和浏览器清除待验。按 [DEC-035](adr/ADR-005-account-lifecycle-and-audit.md#当前登录退出)，未知、过期或已经退出不改历史。若命中 rotated，按 §2.3 撤销同用户同族剩余凭证，重放与退出审计同事务，退出完成仍为 204。每次请求必记 auth.logout。依赖或审计失败、提交结果不明返回 503 `DEPENDENCY_UNAVAILABLE`，不得自动重试。

- 有 refresh Cookie 时先执行 §1.7 的来源与 CSRF 校验，通过后仅撤销当前有效记录（`revoked_reason=logout`）并清除两个 Cookie。空值也算携带，不能改走 Bearer。校验失败不改变会话，提交匿名失败审计后返回 403。无法完成必需审计时按依赖故障处理。
- 无 Cookie 但带 Bearer 时仅返回幂等 204，不据此执行 Cookie 撤销，也不能绕过已有 Cookie 的 CSRF 校验。失效 Bearer 按匿名无变化处理。两种凭证均缺失返回 401 `AUTH_REQUIRED`。
- 受限退出同样清除前端内存与相关标签状态。无 Cookie 时没有可撤销的刷新记录，受限 access 仍遵守普通登出的剩余时效和用途限制。
- 响应：`204 No Content`。**不返回"已登出"以外的信息**，避免泄露 token 是否存在。

### 2.5 `GET /auth/me` 响应要点

普通会话示例仅展示字段结构，权限数组已节选，完整映射见 DATA_MODEL §3.6。

```json
{
  "data": {
    "id": "uuid", "username": "engineer01", "displayName": "张工",
    "isPlatformAdmin": false,
    "mustChangePassword": false,
    "platformRoles": [],
    "permissions": ["tenant:read", "device:read", "device:write", "template:publish"],
    "tenants": [{ "id": "uuid", "name": "某制造业企业", "role": "delivery_engineer", "permissions": ["...该租户内生效的权限..."] }]
  },
  "meta": { "requestId": "req-abc-123", "traceId": "bcdf2a58-2693-4cf0-a650-8ce21a6d30a4" }
}
```

- `permissions` 是**当前用户跨租户的权限并集**，只用于 UI 渲染；实际判定时按租户重新计算（同一用户在 A 租户是 delivery_engineer、在 B 是 customer_viewer）。
- `tenants[].permissions` 对应单个租户，平台能力与成员角色分开表达。前端按标签页选择目标，仅向表中指定的位置传参。切换时隔离缓存，刷新后保留原请求目标，不将权限并集或租户列表回传作为授权依据。
- 受限 `/auth/me` 的 `data` 仅含 `id`、`username`、`mustChangePassword: true`。不返回角色、权限、平台标记或租户集合。

**本人改密**　普通与受限会话均需提交 `oldPassword` 和 `newPassword`。旧密码错误返回 401 `AUTH_INVALID_CREDENTIALS`，不触发静默刷新。新旧相同、输入缺失或策略不满足返回 400 `VALIDATION_ERROR`。校验失败不修改密码或解除改密要求，禁止回显输入。

按 [DEC-036](adr/ADR-005-account-lifecycle-and-audit.md#本人改密与登录计数)，认证通过后先核对输入与新密码策略，再核验旧密码。保留首尾空格，新旧按原值比较。新密码为 15～128 个可打印 Unicode 字符，小写、大写、十进制数字、非字母数字且非空白的符号至少三类，casefold 后不得与用户名相同。成功与拒绝均须审计，不改变登录计数。依赖、审计或提交确认异常返回 503 `DEPENDENCY_UNAVAILABLE`，不能断定未提交，不自动重试。[服务已测](TEST_PLAN.md#本人改密验证)，HTTP 与浏览器待验。

成功时更新密码哈希、清除改密标记、递增认证版本、撤销全部有效 refresh 并写审计，提交后清空两个 Cookie，返回 204。客户端清空各标签旧会话并跳转登录，必须用新密码重新认证。并发改密在锁内重验版本，后到的旧令牌返回 401 `AUTH_TOKEN_REVOKED`。

### 2.6 用户管理（`DEC-008`）

**入口区分**　[首个平台管理员](../scripts/README.md#首个平台管理员)只能离线初始化。该工具不签发令牌，不提供匿名注册、补权或重置 API。下列用户管理接口仍要求已授权的身份。首建设置的改密标记不等于受限登录已实现。

| 方法 | 路径 | 权限码 | 范围 | 审计 | 说明 |
|---|---|---|---|---|---|
| GET | `/users` | `user:read` | 平台或查询 | 按需 | 平台用户列表或授权租户成员列表 |
| POST | `/users` | `user:write` | 平台 | 必记 | 创建用户 |
| GET | `/users/{userId}` | `user:read` | 平台 | 按需 | 详情（不含密码哈希、不含 token 信息） |
| PATCH | `/users/{userId}` | `user:write` | 平台 | 必记 | 改 displayName / email |
| POST | `/users/{userId}/disable` | `user:write` | 平台 | 必记 | 禁用：撤销全部 refresh、写审计 |
| POST | `/users/{userId}/enable` | `user:write` | 平台 | 必记 | 启用 |
| POST | `/users/{userId}/unlock` | `user:write` | 平台 | 必记 | 由其他平台管理员解锁，必填 `reason`，成功返回 204 |
| POST | `/users/{userId}/reset-password` | `user:write` | 平台 | 必记 | 管理员重置密码：撤销全部 refresh、写审计、强制下次登录改密 |
| PUT | `/users/{userId}/platform-roles` | `user:write` + 平台级 | 平台 | 必记 | 授予/收回 `platform_admin`（同步 `is_platform_admin`） |

`GET /users` 省略租户参数时仅限平台管理员。带 `tenantId` 时另需该租户 `member:read`，与 `user:read` 必须由同一目标成员角色或同一有效平台角色同时提供。只返回其成员，分页总数也按租户计算。租户管理员不得由此访问平台用户详情或更改账号。

**GET /users 分页**　按 [DEC-040](adr/ADR-003-tenant-authorization-context.md#用户列表与总数)，只接受 tenantId、page、pageSize，各最多一次。page 默认 1，上限 2147483647。pageSize 默认 20，上限 100。只接受无前导零的 ASCII 十进制正整数。非法或重复参数返回 400 VALIDATION_ERROR。按用户 UUID 升序，同一语句计算本页和总数。越过末页仍返回 200、空数组与实际总数。零人时 totalPages 为 0。不同页是独立请求，成员变动可能改变下一页。

平台总表包含无成员用户，单租户仅含未移除的当前成员。均排除软删除用户，保留禁用、锁定账户。每项仅含 id、username、可为空的 displayName。仅省略租户的平台总表增加 status（active、disabled、locked）。即使依据是平台角色，指定租户时也不含 status。平台读取必记审计。业务异常与依赖故障按 §1.2、§1.6 处理。

示例为有权访问的单租户名册，示例编号仅用于说明格式。

```json
{
  "data": [{"id": "00000000-0000-0000-0000-000000000001", "username": "lin", "displayName": "小林"}],
  "page": {"page": 1, "pageSize": 20, "total": 1, "totalPages": 1},
  "meta": {"requestId": "req-list-70", "traceId": "bcdf2a58-2693-4cf0-a650-8ce21a6d30a4"}
}
```

规则：

- 创建用户要求 `username` 全局唯一（冲突返回 409 `CONFLICT`），平台管理员在请求体提交 `initialPassword`。重置接口由平台管理员提交 `newPassword`，本人改密提交 `oldPassword` 与 `newPassword`。新密码必须满足长度与复杂度要求，缺失或不符合策略返回 400 `VALIDATION_ERROR`，不得自动生成替代密码。本人改密规则见 §2.5，管理员创建及重置仍须独立验证授权。
- 密码仅作写入或验证输入。管理员另行安全交付，服务端不返回初始密码、重置密码、哈希或提示片段。审计只记操作、对象与结果。新建和重置均设为必须改密，按 §2.2 进入受限会话。重置不能解除锁定或禁用。
- 禁止禁用自己、禁用或降级最后一名可用的 `platform_admin`。并发操作须串行复核，违反最后管理员保护时返回 `409 LAST_ADMIN_PROTECTED`。
- 本人改密、管理员重置、禁用、锁定均递增 `auth_version` 并撤销全部有效 refresh。提交后新请求使用旧 access 返回 401 `AUTH_TOKEN_REVOKED`。普通登出保留 DEC-006 的剩余窗口。启用和解锁均不恢复旧会话。
- `POST /users/{userId}/unlock` 请求体示意为 `{"reason":"已核验本人身份"}`。原因只允许非空、安全的简要说明，缺失或空白返回 400 `VALIDATION_ERROR`。仅其他持 `user:write` 的平台管理员可执行，权限不足返回 403 `AUTHZ_FORBIDDEN`，目标不存在返回 404 `RESOURCE_NOT_FOUND`。
- 仅 `locked` 可解锁。并发请求串行复核，无效状态、重复解锁和尝试解锁禁用账户均返回 400 `INVALID_STATE_TRANSITION`。成功后恢复 `active`，清零失败计数和锁定时间，保留改密标记。`enable` 仅接受 `disabled`。锁定后再禁用仍须经正式启用操作才能恢复。最后管理员锁定按 ADR-005 受控恢复，禁止提供绕过鉴权的公共入口。
- 用户创建后**默认不属于任何租户**，需通过成员关系授权。

### 2.7 角色与租户成员

| 方法 | 路径 | 权限码 | 范围 | 审计 | 说明 |
|---|---|---|---|---|---|
| GET | `/roles` | `role:read` | 平台或查询 | 按需 | 预置角色列表、`isSystem` 与权限摘要 |
| GET | `/roles/{roleId}/permissions` | `role:read` | 平台或查询 | 按需 | 角色的权限码清单 |
| GET | `/tenants/{tenantId}/members` | `member:read` | 路径 | 按需 | 租户成员列表（含角色） |
| POST | `/tenants/{tenantId}/members` | `member:write` | 路径 | 必记 | 添加成员：`{ "userId": "uuid", "roleCode": "delivery_engineer" }` |
| PATCH | `/tenants/{tenantId}/members/{memberId}` | `member:write` | 路径 | 必记 | 改成员角色 |
| DELETE | `/tenants/{tenantId}/members/{memberId}` | `member:write` | 路径 | 必记 | 移除成员（软删，保留审计） |

两个角色查询省略租户参数时仅限平台管理员，可查看五个预置角色。带 `tenantId` 时另需该租户 `member:read`，仅返回四个租户角色及其权限，查询平台角色详情返回 404。

规则：

- V1 **不支持自定义角色**（`DEC-009`）；`POST /roles` 与 `PUT /roles/{id}/permissions` 在 V1 返回 `400 INVALID_STATE_TRANSITION`，若后续开放必须先在文档给出决策记录。
- `roleCode` 必须是 `scope='tenant'` 的角色；把 `platform_admin` 塞进成员关系一律 `VALIDATION_ERROR`。
- 添加成员必须显式提交 `userId` 与租户级 `roleCode`。用户不存在返回 400 `VALIDATION_ERROR`，已禁用或锁定返回 403 `ACCOUNT_LOCKED`。已存在有效关系或并发重复创建返回 409 `CONFLICT`。
- 成员关系变更写审计（`member.add` / `member.update` / `member.remove`，含 from/to 角色）。
- 移除成功返回 204，保留旧行并写入 `removed_at` 和 `removed_by`。列表和总数排除已移除记录。修改成员时，已在目标租户范围内但缺少 `member:write` 则先返回 403 `AUTHZ_FORBIDDEN`，不查子目标。重复删除、修改旧 ID 或访问其他租户下的成员 ID，按 §1.6 在已获授权的路径内统一返回 404 `RESOURCE_NOT_FOUND`。
- 重新加入生成新 `memberId`，按本次角色生效。改角色或移除提交后，下一请求按最新有效关系重算。仅成员变更不递增全局认证版本，不影响其他租户。

---

## 3. 租户 `/api/v1/tenants`

| 方法 | 路径 | 权限码 | 范围 | 审计 | 说明 |
|---|---|---|---|---|---|
| POST | `/tenants` | `tenant:write` | 平台 | 必记 | 创建客户租户 |
| GET | `/tenants` | `tenant:read` | 可见集合 | 按需 | 列表；平台管理员可见全部 |
| GET | `/tenants/{tenantId}` | `tenant:read` | 路径 | 按需 | 详情（含设备数、事件量摘要），显式越界按 §1.6 拒绝 |
| PATCH | `/tenants/{tenantId}` | `tenant:write` | 路径 | 必记 | 修改名称/联系方式/时区 |
| POST | `/tenants/{tenantId}/disable` | `tenant:write` | 路径 | 必记 | 停用（不删数据），需二次确认参数 `confirm=true` |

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

| 方法 | 路径 | 权限码 | 范围 | 审计 | 说明 |
|---|---|---|---|---|---|
| POST | `/tenants/{tenantId}/devices` | `device:write` | 路径 | 必记 | 在租户下登记设备、端点与默认关闭的接入配置 |
| GET | `/tenants/{tenantId}/devices` | `device:read` | 路径 | 按需 | 列表（支持 `status`、`deviceType`、`keyword` 过滤） |
| GET | `/devices/{deviceId}` | `device:read` | 资源 | 按需 | 详情 |
| PATCH | `/devices/{deviceId}` | `device:write` | 资源 | 必记 | 修改名称/型号/来源白名单 |
| POST | `/devices/{deviceId}/enable` | `device:write` | 资源 | 必记 | 启用 |
| POST | `/devices/{deviceId}/disable` | `device:write` | 资源 | 必记 | 停用（不删数据） |
| GET | `/devices/{deviceId}/health` | `device:read` | 资源 | 按需 | 健康视图：最近接收时间、近 1h/24h 接收量、解析成功率、隔离率 |
| GET | `/devices/{deviceId}/endpoints` | `device:read` | 资源 | 按需 | 接入端点列表，字段见 §4.1 |
| PUT | `/devices/{deviceId}/ingestion` | `ingestion:write` | 资源 | 必记 | 写入接入配置（开关、限流、批量、HTTP 只写凭证） |

创建请求：

```json
{
  "name": "factory-fw-01",
  "deviceType": "firewall",
  "vendor": "Hillstone",
  "product": "SG-6000",
  "model": "E3960",
  "firmware": "5.5R3",
  "sourceIpAllowlist": ["10.20.1.1"],
  "endpoints": [
    { "protocol": "syslog_tcp", "listenPort": 1514, "framing": "newline" }
  ]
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
  },
  "meta": { "requestId": "req-abc-123", "traceId": "bcdf2a58-2693-4cf0-a650-8ce21a6d30a4" }
}
```

> 三个 status 分开给：`deviceStatus`（在线/启用）、`parse`（处理质量）、`delivery`（投递质量）。**不允许合并成一个 `status`。**

### 4.1 接入端点管理

[DEC-024](ARCHITECTURE.md#414-入站端点归属) · V1 随设备创建端点，不提供独立端点 CRUD。§4 的 1514 仅演示显式选择。设备 PATCH 和接入 PUT 均不能改绑端口、设备或租户。

| 创建字段 | 约定 |
|---|---|
| `sourceIpAllowlist` | 必填，IPv4 / IPv6 单个主机地址数组，规范化后精确匹配。空数组拒绝全部，显式 null 只允许受控本地开发。修改白名单遵守同一规则 |
| `endpoints` | 必填，1 至 3 项。`protocol` 仅限 `syslog_tcp`、`syslog_udp`、`http`，不可重复。禁止指定归属、状态、ID 或凭证 |
| `listenPort` | Syslog 可省略以自动分配，指定时须为部署许可集合内的整数 1–65535。HTTP 不传 |
| `framing` | 仅 TCP 可传，默认 `newline`，也可选 `octet-counting` |
| `maxMessageBytes` | 可省略，正整数且须能存入 PostgreSQL integer。UDP 默认 8192，TCP 和 HTTP 默认 65536。按接收的消息或请求体字节数校验 |

不合规字段返回 400 `VALIDATION_ERROR`。自动分配时按协议从部署许可集合取最小空闲端口，以[数据库唯一约束](DATA_MODEL.md#端点约束)裁决并发。自动分配遇到端口冲突时换下一个候选，每个候选最多尝试一次。多协议按 `syslog_tcp`、`syslog_udp`、`http` 顺序分配，避免并发时相互等待。显式冲突或无空闲端口返回 409 `CONFLICT`，不透露占用者。无法读取许可配置返回 503 `DEPENDENCY_UNAVAILABLE`。设备、全部端点、默认接入配置与必需成功审计同事务，失败不留部分绑定。按 §1.6 另核对拒绝审计。

`GET /devices/{deviceId}/endpoints` 的列表项返回 `id`、`protocol`、`listenPort`、`framing`、`maxMessageBytes` 与 `status`。不适用的端口和分帧字段返回 null。Syslog 初始 `active`，HTTP 初始 `paused`。状态只表示登记配置，不能证明端口已开放或接入已启用。

**HTTP 端点凭证**　端点预留时保持暂停。具有 `ingestion:write` 的配置方在受控环境生成 32 字节密码学随机数，编码为 64 个小写十六进制字符，安全配置给发送方。首次启用 HTTP 接入前，通过 `PUT /devices/{deviceId}/ingestion` 的只写字段 `pathToken` 提交同一值。只存其文本的 SHA-256 摘要，设备、端点和配置响应禁止返回该值、摘要或完整地址。

- 首次启用缺凭证、显式空值或格式不符返回 400 `VALIDATION_ERROR`。已配置时省略该字段则保留，提交新值时原子替换。重复配置同一端点当前值不产生副作用，与其他端点冲突返回 409 `CONFLICT`，失败保留原绑定且不泄露归属。
- 未登记 HTTP 却提交 `pathToken` 返回 400。已登记 HTTP 时，首次打开设备接入总开关必须已有摘要或同次提供有效凭证，更新凭证和开关须原子提交。首次配置凭证后 HTTP 端点转为 `active`，总开关关闭时所有协议仍拒收。
- 替换提交后旧值不再有效，遗失只能更换。审计记录操作与结果，排除新旧值。接入时的拒绝规则见 §9.1。

#### 批量参数

[DEC-025](ARCHITECTURE.md#原始日志批量写入) · `PUT /devices/{deviceId}/ingestion` 的 `batchSize` 只影响 Syslog。配置片段 `{"batchSize":50}` 表示每个 Syslog 端点分别最多收集 50 条。等待上限固定为 100 毫秒，调整条数从下一批生效。

- 允许整数 1 至 100，1 表示逐条。省略保留现值，显式 null 恢复默认 100。仅登记 HTTP 的设备不得提交该字段。非法值返回 400 `VALIDATION_ERROR`，旧配置不变。
- HTTP 固定按请求提交，不参与跨请求凑批。含 HTTP 和 Syslog 的设备仍须遵守 §4.1 的凭证要求。

---

## 5. 解析模板 `/api/v1/parser-templates`

| 方法 | 路径 | 权限码 | 范围 | 审计 | 说明 |
|---|---|---|---|---|---|
| POST | `/parser-templates` | `template:write` | 查询 | 必记 | 创建模板（主记录 + 首个 draft 版本） |
| GET | `/parser-templates` | `template:read` | 查询 | 按需 | 列表（`vendor`/`parserType`/`status` 过滤；含平台级公共模板） |
| GET | `/parser-templates/{templateId}` | `template:read` | 查询＋资源 | 按需 | 详情、当前发布版 `publishedVersion` 和版本列表，含各版本状态、发布人和时间 |
| GET | `/parser-templates/{templateId}/versions/{version}` | `template:read` | 查询＋资源 | 按需 | 单个版本完整配置 |
| POST | `/parser-templates/{templateId}/versions` | `template:write` | 资源 | 必记 | 基于某版本另存新草稿，返回新 `versionId` 和 `version` |
| POST | `/parser-templates/{templateId}/versions/{version}/test` | `template:test` | 查询＋资源 | 按需 | 用样例日志试解析（不保存试解析业务数据、不改状态） |
| POST | `/parser-templates/{templateId}/versions/{version}/publish` | `template:publish` | 资源 | 必记 | 独立校验已保存草稿，按[模板发布契约](#模板发布契约)替换当前发布版 |
| GET | `/devices/{deviceId}/parser-binding` | `template:bind` + `template:read` | 资源 | 按需 | 查询本设备的当前绑定和历史供回滚选择，按 §1.4 配置列表分页 |
| POST | `/devices/{deviceId}/parser-binding` | `template:bind` + `template:read` | 资源 | 必记 | 绑定设备到指定模板版本 |
| POST | `/devices/{deviceId}/parser-binding/rollback` | `template:bind` + `template:read` | 资源 | 必记 | 将绑定回退到历史版本（不修改历史版本内容） |

`POST /parser-templates?tenantId=<uuid>` 创建租户私有模板，省略目标不会创建公共模板。列表包含该租户私有模板与可见的公共模板。模板详情、版本读取和试解析须用 `tenantId` 指定使用方，校验模板为该租户私有或平台公共，版本必须属于指定模板。版本创建和发布按资源归属授权，租户无权修改公共模板（403）。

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
    "inputSource": "client",
    "parsedFields": { "src_ip": "[REDACTED]", "dst_ip": "[REDACTED]", "dst_port": 443, "action": "deny" },
    "mappedEvent": { "source": { "ip": "[REDACTED]" }, "destination": { "port": 443 } },
    "validationErrors": [
      { "field": "event_type", "code": "MAP_REQUIRED_MISSING", "message": "必填字段 event_type 未映射" }
    ],
    "errorCode": "MAP_REQUIRED_MISSING",
    "durationMs": 4
  },
  "meta": { "requestId": "req-abc-123", "traceId": "bcdf2a58-2693-4cf0-a650-8ce21a6d30a4" }
}
```

`overrideConfig` 允许编辑中试解析。接口保留四段结构，`inputSource: "client"` 指向调用者本次本地输入，另三段为 `parsedFields`、`mappedEvent`、`validationErrors`。前端仅在当前编辑区展示对应样例，服务端不回显 `sampleLog` 或配置原文。成功和解析失败均按 §6 过滤嵌套值和错误，不可安全展示的结果段返回 `null`，保留安全阶段与错误码。

同租户普通试解析不写任何表。任何试解析均不保存样例、解析结果或事件。跨租户审计仍按 §1.6 执行，只记录操作元数据。

### 5.2 绑定与回滚

#### 绑定与回滚契约

[DEC-027](ARCHITECTURE.md#设备模板绑定) · 三个请求均按设备实际归属判权，必须同时具备 `template:bind` 和 `template:read`。每次复核私有模板同租户或公共模板可读，禁止从历史 ID 推断授权。停用租户只读。

`GET /devices/{deviceId}/parser-binding?page=1&pageSize=20` 按 `effectiveFrom`、`bindingId` 降序返回 §1.1 页码列表。每项含 `bindingId`、`templateId`、`version`、`effectiveFrom`、`effectiveTo`。第一页首项为当前记录，`effectiveTo=null`，从未绑定则列表为空。回滚只选已关闭的记录。切换后从第一页重查。

`POST /devices/{deviceId}/parser-binding` 首次绑定示例，后续切换将 `expectedBindingId` 换成最新读到的当前 ID。

```json
{ "templateId": "cc66e2fa-828c-4f56-8cf5-0ca847daf275", "version": 3, "expectedBindingId": null, "effectiveNote": "样例验证通过" }
```

`POST /devices/{deviceId}/parser-binding/rollback` 回滚示例。目标为本设备历史绑定 ID，可区分不同模板下相同的版本号。

```json
{ "expectedBindingId": "dae1f13e-ea4d-4e86-b3b4-124462c78021", "targetBindingId": "c2320fac-7e5f-4175-9217-f09a851a21f6", "reason": "解析字段异常" }
```

- `expectedBindingId` 必填，仅首次绑定允许显式 null。ID 用 UUID，版本为正整数。`effectiveNote` 可省略，`reason` 必填，说明均为去空白后 1 至 200 字符。拒绝 `targetVersion`、归属声明和无效输入，返回 400 `VALIDATION_ERROR`。
- 按 §1.6 拒绝不可见设备、版本不存在或历史不属于该设备的请求（404 `RESOURCE_NOT_FOUND`）。显式引用其他租户私有模板返回 403 `TENANT_SCOPE_DENIED`，不泄露详情。缺操作权限返回 403 `AUTHZ_FORBIDDEN`。
- 锁内预期与当前不符（含并发首次绑定或重复提交）返回 409 `CONFLICT`。先重查，禁止自动覆盖。普通绑定只接受 `published`。回滚接受合法历史中的 `published` 或 `superseded`，目标为当前行、目标与当前模板及版本均相同、版本状态不合规均返回 409 `INVALID_STATE_TRANSITION`。
- 两个 POST 成功返回 200，`data` 为新绑定，字段同列表项。`device.parser_bind` 或 `device.parser_rollback` 与切换同事务，按 §1.6 记录操作者、设备、前后绑定 ID、模板 ID、版本及结果，回滚另记目标 ID。禁止记录请求原文、自由文本、日志或凭证。必需审计不可用返回 503 `DEPENDENCY_UNAVAILABLE` 并回滚。拒绝审计按 §1.6 执行。

### 5.3 发布版本

#### 模板发布契约

[DEC-028](ARCHITECTURE.md#模板发布事务) · `POST /parser-templates/{templateId}/versions/{version}/publish`。例如已有 v1，要发布 v2，路径选 v2，请求体如下。

```json
{ "expectedVersionId": "65766199-09d8-4ef2-9b5f-d31beae67958", "expectedPublishedVersion": 1 }
```

请求只接受两个必填字段。`expectedVersionId` 是版本列表或详情中用户确认的目标草稿 `versionId`（UUID）。已保存规则不原地修改，编辑后另存新版本。`expectedPublishedVersion` 是模板详情的 `publishedVersion`，首次发版显式传 null，其他情况为正整数。禁止携带样例、`overrideConfig`、状态、发布人或客户端测试结果。服务端按 §1.6 复核目标和 `template:publish` 权限。租户不能发布公共模板。

成功返回 200，以下为 §1.1 的 `data` 示例。模板详情及版本读取返回同名发布字段。`publishedBy` 取实际操作者的用户 ID，和草稿创建者分开。未发布时发布人和时间均为 null，被取代后保留原值。

```json
{
  "templateId": "cc66e2fa-828c-4f56-8cf5-0ca847daf275",
  "versionId": "65766199-09d8-4ef2-9b5f-d31beae67958",
  "version": 2,
  "status": "published",
  "publishedBy": "3266411b-74f8-49a8-8c5e-54908d8e625c",
  "publishedAt": "2026-12-16T02:00:00Z"
}
```

| 条件 | 响应 | 处理 |
|---|---|---|
| 输入非法、缺少预期或附带未声明字段 | 400 `VALIDATION_ERROR` | 不修改版本 |
| 不可见模板、版本不属于该模板 | 404 `RESOURCE_NOT_FOUND` | 不暴露实际归属。权限不足或租户操作公共模板按 §1.6 返回 403 |
| 复核时目标已处于 `test_failed`、`published`、`superseded` 或其他非草稿状态 | 400 `INVALID_STATE_TRANSITION` | 优先于预期比较，重复请求不新增发布效果。停用租户也拒绝发布 |
| 草稿 UUID 不符、当前发布版与预期不同或校验输入过期 | 409 `CONFLICT` | 丢弃校验结果，重查后由用户确认 |
| 当前版未变但草稿版本号不高于当前版 | 400 `INVALID_STATE_TRANSITION` | 不允许通过发布倒退。设备回滚走 §5.2 |
| 保存的规则不合格 | 422 `UNPROCESSABLE_ENTITY` | `test_failed` 和失败审计已提交，保留旧发布版。提示修正后另存新版本 |
| 依赖、必需审计不可用或无法确认提交结果 | 503 `DEPENDENCY_UNAVAILABLE` | 已知未提交则无部分变更。响应丢失或结果未知先查目标版本和当前版，不自动重发 |

按 §1.6 记录 `template.publish`、操作者、范围、模板、目标与原发布版本、结果和安全原因码。成功审计与版本替换同事务。提交状态不明须按[本次审计 ID](ARCHITECTURE.md#模板发布事务)复核，不按客户端请求 ID 推断。不得记录样例、配置正文、SQL 或异常原文。旧版被取代不改变设备绑定。

---

## 6. 事件查询 `/api/v1`

| 方法 | 路径 | 权限码 | 范围 | 审计 | 说明 |
|---|---|---|---|---|---|
| GET | `/raw-events` | `event:read` | 查询或显式跨租户 | 按需 | 原始日志列表（仅脱敏预览） |
| GET | `/raw-events/{rawEventId}` | `event:read` | 资源 | 按需 | 原始日志详情（处理状态、关联事件，正文限制见下） |
| GET | `/events` | `event:read` | 查询或显式跨租户 | 按需 | 标准事件列表 |
| GET | `/events/{eventId}` | `event:read` | 资源 | 按需 | 事件详情（含 rawEventId、模板版本、投递记录） |
| GET | `/quarantined-events` | `event:read` | 查询或显式跨租户 | 按需 | [只读隔离列表](#隔离区查询)，支持处置状态、错误码、设备和时间筛选 |
| GET | `/quarantined-events/{id}` | `event:read` | 资源 | 按需 | 隔离详情（含脱敏预览与错误定位） |

以下查询参数只用于三个列表接口，详情按资源归属判定。

| 参数 | 说明 |
|---|---|
| `tenantId` | 单租户列表必填。仅显式 `scope=all` 可替代，二者互斥 |
| `deviceId` | 可选 |
| `from` / `to` | 按[事件游标契约](#事件游标契约)分别取接收时间、事件时间或隔离失败时间 |
| `status` | 原始记录按处理状态，标准事件按投递汇总状态。隔离列表按 `resolution_status` 过滤，仅接受 `open` 或 `ignored` |
| `errorCode` | 仅隔离列表，按稳定错误码过滤 |
| `keyword` | 只匹配已授权且允许展示的脱敏预览或安全摘要。不得对隐藏原文做匹配、计数或生成命中片段 |
| `before` / `pageSize` | 见 §1.4。三个列表的 `scope=all` 仍须逐页核对权限和审计 |

规则：

- `event:read` 仅授予查询资格。原始日志列表、详情和隔离详情只返回安全元数据和 `preview`，不暴露 `raw_message`、`rawMessage` 或全文下载。平台管理员和 `scope=all` 同样适用。依靠记录 ID、时间、状态、模板版本与关联 ID 追溯。
- 服务端从允许展示的字段生成摘要，先递归过滤对象和数组中的敏感值，再按 Unicode 码点截取前 512 个字符。原文即使更短也不得直接返回。`truncated` 仅表示安全摘要超长，超限为 `true`，否则为 `false`。无法安全提取、格式异常或过滤失败时返回 `preview: null`、`truncated: false`，不回退到原文。
- **正文到期（DEC-021）。** 原始列表、原始详情和隔离详情按同一 UTC 查询时刻判定。达到[展示期限](DATA_MODEL.md#保留期限)后，即使因任务保护暂缓物理删除，也只显示可见元数据，返回 `preview: null`、`truncated: false`。同样适用于已清理或异常缺失的正文。禁止用原文参与关键词命中、计数或报告，不得从标准事件反推预览。标准事件按独立授权、过滤和期限查询。
- 例如已授权的 `GET /raw-events/{rawEventId}` 在第 31 天仍有记录时返回 200，预览为空。元数据已清理则详情按 §1.6 返回 404 `RESOURCE_NOT_FOUND`，列表和续页判断均排除该记录。禁止通过空预览推断物理删除已完成。
- 标准事件 `message`、`eventData`、样例、模板结果、投递摘要及报告同样先过滤。仅输出已知安全字段和通过类型、取值校验的值，如受限枚举和合法端口。移除凭证、未知键和自由文本中的不确定内容，敏感定位字段用固定占位符。禁止透传原始嵌套对象。管理响应不改变库内原文或事件数据。
- 例如 `GET /events?tenantId=<uuid>` 按单租户查询。三个列表显式 `?scope=all` 时，须同时具备平台身份、`event:read` 和 `event:read:all`，并写审计，缺权限返回 403。两个参数均缺或同时出现返回 400，包括平台管理员。
- 时间跨度超限、`pageSize` 超限一律 400，不静默裁剪。

**原始日志状态（DEC-020，设计未实现）**　`GET /raw-events` 的 `status` 过滤与 `GET /raw-events/{rawEventId}` 的处理状态均按 [DATA_MODEL §7.1](DATA_MODEL.md#处理状态约束) 取值。`raw_persisted` 包含等待重试，`processing` 表示已领取，`normalized`、`quarantined`、`dead_letter` 分别表示标准化、数据隔离和处理死信。`received` 只在内存中存在，作为过滤值返回 400 `VALIDATION_ERROR`。

详情提供 `attemptCount`、`nextAttemptAt`、`processedAt`、`lastErrorCode` 和 `lastErrorAt`，可空字段没有值时返回 `null`。只返回安全错误码，禁止暴露租约身份、原始异常和输入值。示例请求 `GET /raw-events?tenantId=<uuid>&status=dead_letter` 只查目标租户的处理死信。仍按 §1.6 校验范围及 `event:read`，其中不包含投递失败。下游 `/deliveries/{deliveryId}/retry` 不接受原始日志 ID 作为处理死信恢复依据，本轮不增加管理写接口。

### 隔离区查询

[DEC-029](ARCHITECTURE.md#隔离终态与处置) · 仅有列表和详情 GET。列表省略 `status` 时包含两种处置状态，其他值返回 400 `VALIDATION_ERROR`。处置状态参与 §1.4 的游标校验。详情按隔离 ID 判权，列表的跨租户授权、脱敏与审计仍按 §1.6、§6 执行。

列表和详情均提供 `id`、`rawEventId`、`deviceId`、`parserTemplateId`、`parserTemplateVersion`、`stage`、`errorCode`、固定安全说明 `errorMessage`、`failedAt` 及下列处置字段。详情另按 §6 返回安全预览。以下为同一条记录在核准清理前后的字段片段。

```json
{ "resolutionStatus": "open", "retryable": false, "resolvedAt": null }
```

```json
{ "resolutionStatus": "ignored", "retryable": false, "resolvedAt": "2026-12-16T02:00:00Z" }
```

`resolvedAt` 是处置时间。两种情况下原始记录均为 `quarantined`。正文到期后即使仍为 `open`，预览也为空，不能据此推定已清理。管理面无处置、重新处理或转发接口。`event:read` 和 `delivery:retry` 均不授予维护权限。

### 标准事件的多目标投递（DEC-022）

标准事件的 `status` 筛选按 [delivery_status 枚举](DATA_MODEL.md#投递一致性约束)。列表和详情返回 `deliveryStatus` 与 `deliverySummary`。尚未路由时分别为 `pending` 和 `null`。确认无目标时为 `not_required` 和全零计数。各计数必须来自同一快照，合计等于 `total`。示例为 `data` 内的字段片段。

`{"deliveryStatus":"retrying","deliverySummary":{"total":3,"pending":0,"retrying":1,"delivered":1,"deadLetter":1}}`

详情中的投递记录按资源归属复核 `delivery:read`，不借事件详情暴露目标配置。状态按[汇总规则](ARCHITECTURE.md#多目标状态汇总)计算。明细只含 §7 的安全字段。

---

## 7. 下游转发 `/api/v1`

| 方法 | 路径 | 权限码 | 范围 | 审计 | 说明 |
|---|---|---|---|---|---|
| POST | `/destinations` | `destination:write` | 查询 | 必记 | 按 `?tenantId=<uuid>` 创建目标，HTTP 凭证加密，Syslog 不接收凭证 |
| GET | `/destinations` | `destination:read` | 查询 | 按需 | 列表（**不返回凭证**，只返回 `secretConfigured: true/false`） |
| GET | `/destinations/{destinationId}` | `destination:read` | 资源 | 按需 | 详情 |
| PATCH | `/destinations/{destinationId}` | `destination:write` | 资源 | 必记 | 修改（仅 HTTP 允许 `secret`，传空表示不变） |
| POST | `/destinations/{destinationId}/test` | `destination:write` | 资源 | 必记 | 连通性测试（发一条测试事件或握手） |
| GET | `/deliveries` | `delivery:read` | 查询 | 按需 | 投递记录列表（按 `status`/`destinationId`/时间过滤） |
| POST | `/deliveries/{deliveryId}/retry` | `delivery:retry` | 资源 | 必记 | 申请立即调度，仅死信或等待退避的记录，必须带版本 |

重试与清理按[同一锁序](DATA_MODEL.md#清理顺序)复核。重试先提交则不得删除在途数据，清理先完成且资源已不存在则按 §1.6 返回 404。不得重建已清理记录或使用缺失的必需正文发起投递。

HTTP 目标创建示例

```json
{
  "name": "客户 SIEM",
  "type": "http",
  "format": "json",
  "config": { "url": "https://siem.customer.local:8443/ingest", "timeoutMs": 5000, "headers": { "X-Source": "secdata-hub" } },
  "secret": "<仅写入时提供的凭证>",
  "maxAttempts": 5,
  "backoffBaseMs": 1000,
  "backoffMaxMs": 300000
}
```

规则：

- HTTP 目标的 `secret` 是唯一凭证输入，沿用更新时传空表示不变的约定。列表、详情、写入与连通性测试响应只用 `secretConfigured` 布尔值表示配置状态。Syslog 始终为 `secretConfigured: false`。不返回明文、密文、指纹或片段。禁止从 URL、查询串、`config.headers` 等普通字段提交凭证，违规返回 400 `VALIDATION_ERROR`。生产携带凭证的 HTTP 目标必须使用 HTTPS。
- 目标配置返回 `version`，有效变更递增。`config.timeoutMs`、`maxAttempts`、`backoffBaseMs`、`backoffMaxMs` 的范围见 [DATA_MODEL §8.1](DATA_MODEL.md)。重复来源、非正数、超出列范围或退避上限小于基数时返回 400 `VALIDATION_ERROR`。
- 下游异常、投递记录与测试结果只返回安全的错误类别、状态码、耗时及过滤后的摘要。禁止透传下游响应头、正文或堆栈。
- 连通性测试超时上限 10s，超时返回 `504 UPSTREAM_TIMEOUT`；结果不写入投递记录（区分"测试"与"真实投递"）。
- 已路由事件不自动追加目标。配置变更不修改历史尝试，不得自动把旧任务发往改动后的地址。

### Syslog 目标配置

[DEC-023](ARCHITECTURE.md#syslog-输出契约) 仅约束 Syslog。沿用 §1.6 的租户与权限校验。创建示例为 `POST /api/v1/destinations?tenantId=<uuid>`，下列地址仅用于说明参数，不用于实际发送。

```json
{
  "name": "验收接收端",
  "type": "syslog_tcp",
  "format": "json",
  "config": {
    "host": "192.0.2.10",
    "port": 5514,
    "timeoutMs": 5000,
    "maxMessageBytes": 65536
  }
}
```

| 参数 | 创建、修改与读回 |
|---|---|
| `type`、`format` | `syslog_tcp` 或 `syslog_udp`。格式只允许 `json`，创建省略取 `json`。拒绝 `raw`、`cef`、换行分帧和自定义头。UDP 示例将类型改为 `syslog_udp` 并将上限改为 1200 |
| `config.host`、`config.port` | 必填单一主机名或 IP 和 1 至 65535 的整数端口。禁止 URL、用户信息、路径、控制字符及未核准的目标地址 |
| `config.timeoutMs` | 正整数，默认 5000，限制一次尝试的总时长。独立存储于 `timeout_ms` |
| `config.maxMessageBytes` | 正整数，TCP 默认及上限 65536，UDP 默认及上限 1200。存入 `config.max_message_bytes`。单位为完整 Syslog 报文字节，TCP 的长度前缀另算 |
| 其他 | 顶层重试参数同 HTTP。Syslog 禁止提交 `secret`（包括空值）、HTTP 头、地址 URL 和额外 `config` 字段。禁止重复参数来源 |

PATCH 合并后按完整目标复核。切换协议必须显式提交完整、适用的新配置，禁止沿用其他协议的凭证或私有参数。HTTP 改为 Syslog 时在同一事务清除已存密文和指纹，并记录配置变更审计。有效变更递增版本。校验失败返回 400 `VALIDATION_ERROR`，不保存、不发送、不回显输入。读取时按上述 API 字段名返回已生效值。重试请求不能改写目标配置或授权范围。

连通性测试只使用已核验的已存目标和合成数据，遵守相同的出站限制及 §7 的超时、权限和审计要求。不得借此提交任意报文或临时目标。TCP 建连成功仅说明可建连，UDP 本地发送成功无法验证对端可达。两者都不能代替接收端解析验收。

### 投递查询与结果

Syslog 的 `delivered` 仅表示本地发送完成。`lastHttpStatus`、`httpStatus` 和 `responseSnippet` 均为空。超长、编码失败或临时写入错误按[错误分类](DATA_MODEL.md#syslog-错误分类)展示。合法清理正文后仍可重试 Syslog，关联元数据与标准事件必须存在且一致。

**投递查询。** `GET /deliveries?tenantId=<uuid>` 按创建时间、目标和状态过滤。每行代表一个 `(eventId, destinationId)`，返回 `deliveryId`、`eventId`、`destinationId`、`status`、`version`、`destinationVersion`（本轮核准）、`currentDestinationVersion`（目标当前版本）、`attempts`、`roundAttempts`、`inFlight`、`nextAttemptAt`、`createdAt`、`deliveredAt`、`lastErrorCode`、`lastHttpStatus`。可空值没有内容时为 `null`。`inFlight` 表示尚有未结束尝试，租约到期而未回收时仍禁止人工重试。

投递列表按[事件游标契约](#事件游标契约)翻页，仅允许 `tenantId`，不支持 `scope=all`。列表筛选 `destinationId`、`status` 和可选的 `deliveryId` 均需绑定到游标。一个投递记录只占一行，尝试数不影响分页。

`attemptsDetail` 为按 `attemptNo` 降序的数组，无尝试时为 `[]`。每项提供 `attemptNo`、`destinationVersion`、`startedAt`、`finishedAt`、`result`（`in_flight/success/failed/unknown`）、`errorCode`、`httpStatus` 及可安全展示的 `responseSnippet`。在途结束时间为空，结果未知不得展示为送达。禁止输出处理者、租约、凭证或响应原文。列表默认每条仅嵌入最新 10 次，`hasMoreAttempts` 明示剩余。查更早记录时用同一列表的 `deliveryId` 和排他的正整数 `beforeAttemptNo`，保留原租户和时间范围。缺 ID 或非法游标返回 400，越权资源按 §1.6 处理。事件详情同样限制嵌入明细。

`beforeAttemptNo` 仅翻指定记录的尝试明细，与外层 `before` 互斥，混用返回 400。重查该记录时保留窗口与筛选，不移动前端外层列表位置。明细续页仍按 `attemptNo` 降序，取严格小于边界的最多 10 次。

### 手动重试契约

请求示例为 `POST /api/v1/deliveries/{deliveryId}/retry`，JSON 请求体为 `{"expectedVersion":7,"expectedDestinationVersion":3}`。两项均为必填正整数，取自本次查询的 `version` 与 `currentDestinationVersion`。禁止客户端指定地址、替换目标或设置尝试次数。每次提交重新判权和验证版本，不得自动刷新版本后重试。

| 检查顺序 | 行为 |
|---|---|
| 身份、参数和范围 | 按 §1.6 校验。缺失或非法参数返回 400 `VALIDATION_ERROR`，不可见返回 404，缺 `delivery:retry` 返回 403，停用租户返回 400 `INVALID_STATE_TRANSITION` |
| 锁内版本 | 任一版本与当前值不符返回 409 `CONFLICT`，刷新后重新确认 |
| 状态和依赖 | 已成功、首次待投递、在途、已到期等待领取、目标停用、所选格式缺必需正文（Syslog 不依赖正文）或等待退避时核准版本与当前目标版本不一致返回 409 `INVALID_STATE_TRANSITION` |
| 可调度 | `retrying` 在退避期内只提前到期。`dead_letter` 开启新一轮，将人工确认的同一目标当前版本写入本轮记录。两者均置 `retrying`，设置立即到期并递增记录版本，不直接发送 |
| 提交 | 同事务写 `delivery.retry` 成功审计后返回 202。失败审计、并发撤权和依赖故障遵守架构 §9.4，审计不可用时回滚并返回 503 `DEPENDENCY_UNAVAILABLE` |

死信恢复成功响应示例中的 `data` 为 `{"deliveryId":"8690940c-3e41-410c-940a-181464da3c4c","status":"retrying","version":8,"roundAttempts":0}`，外层按 §1.1。202 仅表示已安排。审计记录操作者、目标租户、投递 ID、原状态、原版本、核准版本和结果。版本冲突或响应丢失先重新查询，不能以新请求代替确认。

---

## 8. 指标、审计与报告 `/api/v1`

| 方法 | 路径 | 权限码 | 范围 | 审计 | 说明 |
|---|---|---|---|---|---|
| GET | `/metrics/overview` | `metrics:read` | 查询 | 按需 | 概览：租户数、设备数、24h 接收量、解析成功率、隔离率、投递成功率 |
| GET | `/metrics/ingestion` | `metrics:read` | 查询 | 按需 | 接收量时间序列（按协议/设备） |
| GET | `/metrics/processing` | `metrics:read` | 查询 | 按需 | 处理量、成功率、延迟分位数、积压与 Pending |
| GET | `/metrics/delivery` | `metrics:read` | 查询 | 按需 | 投递成功率、重试数、死信数（按目标） |
| GET | `/audit-logs` | `audit:read` | 查询或平台 | 按需 | 按范围、`actorId`、`action` 和时间只读查询 |
| POST | `/reports/acceptance` | `report:create` | 查询 | 必记 | 生成接入验收报告（异步任务返回 `reportId`） |
| GET | `/reports/{reportId}` | `report:read` | 资源 | 下载必记 | 内容与状态。下载另需 `report:export` |

- `GET /audit-logs?tenantId=<uuid>` 只看该租户记录。仅平台管理员持 `audit:read` 可改用 `?scope=platform` 查看平台级记录（`tenant_id IS NULL`），两种选择互斥。
- `POST /reports/acceptance?tenantId=<uuid>` 按已验证目标创建任务。`GET /reports/{reportId}` 默认返回内容与状态，仅有 `report:export` 且允许导出时可附下载入口。下载使用同一路径 `?download=true`，按报告实际归属再次校验读取与导出权限并审计。无导出权限时直接请求下载返回 403，不发放可绕过鉴权的链接。

指标接口通用要求（对应 `ARCHITECTURE.md` 8.3）：

- 必须显式带 `from`/`to`/`tenantId`；响应内回显 `window` 与 `caliber`（口径说明字符串），例如 `"caliber": "success/(normalized+quarantined), window=1h"`。
- 分母为 0 时返回 `null` 而非 `0`，避免"0% 成功率"的误读。
- 不允许返回硬编码或示例数据；数据不足时返回 `"insufficientData": true`。

**隔离指标（DEC-029）**　设备健康、概览、质量看板和报告按[架构 §8.3](ARCHITECTURE.md#83-质量指标口径)取处理完成时间。`open`、`ignored` 均计入隔离数，授权处置不能算作解析成功或新增一次解析。

**投递指标（DEC-022）。** 概览、设备质量、`/metrics/delivery` 与报告统一按[架构 §8.3](ARCHITECTURE.md#83-质量指标口径)计算。按投递记录 `createdAt` 取 `[from,to)`，在 `asOf` 时刻统计当前快照。按目标分组后用计数重新求总比率，不平均各组百分比。`successRate` 是 0 至 1 的比值，客户端将其转为百分比显示。示例字段为 `{"total":3,"delivered":1,"retryCount":2,"deadLetter":1,"successRate":0.3333333333333333,"insufficientData":false}`。重试次数统计序号大于 1 的尝试，死信数统计当前死信目标。

---

## 9. 运维接口（无版本前缀，不经 `/api/v1`）

| 方法 | 路径 | 认证 | 范围 | 审计 | 说明 |
|---|---|---|---|---|---|
| GET | `/healthz` | 无 | 进程 | 不适用 | 进程存活（不查依赖） |
| GET | `/readyz` | 无 | 进程 | 不适用 | 检查 PostgreSQL 和 Redis，仅返回下方规定的逐项状态 |
| GET | `/metrics` | 无（仅内网） | 内网 | 不适用 | Prometheus 文本格式 |
| POST | `/ingest/{pathToken}` | 路径 token | 登记端点 | 不适用 | Collector 的 HTTP Webhook 接入（**在 collector 进程，不在 backend**） |

**探针契约（P0-09）**　`/healthz` 继续只检查进程存活，不查询外部服务。`/readyz` 须保留 `postgres` 与 `redis` 两个条目。各项只能返回布尔值 `ok` 和固定 `detail`，成功为 `ok`，失败、未初始化或超时均为 `unavailable`。两项都成功返回 200 和 `ready`，任一失败返回 503 和 `not_ready`。不得透传异常类型、连接信息、驱动文本或内部路径。以下示例展示 PostgreSQL 故障、Redis 正常时的 503 响应。

```json
{
  "status": "not_ready",
  "dependencies": {
    "postgres": { "ok": false, "detail": "unavailable" },
    "redis": { "ok": true, "detail": "ok" }
  }
}
```

### 9.1 `POST /ingest/{pathToken}`

- 生产仅通过 HTTPS 接收。按 §4.1 对路径值计算摘要后匹配已登记端点。格式错误、未知或已替换的凭证均按未知处理。代理、应用、异常和指标仅使用固定路由名，不记录真实路径、凭证、摘要或请求正文。
- `application/json` 接受单个 JSON 对象。`application/x-ndjson` 接受 UTF-8 文本，每行一个 JSON 对象，以 LF 或 CRLF 分行，末行可无换行。空请求、空行、JSON 数组、无法解析的行或不支持的类型按 400 `VALIDATION_ERROR` 整体拒绝。此处只校验传输格式，业务字段由 Processor 校验。
- 单请求最多 100 条，原始请求体含分隔符不得超过端点 `maxMessageBytes` 或进程总字节预算，任一超限返回 413 `PAYLOAD_TOO_LARGE`。逐条保存各自原文，去除 NDJSON 行分隔符，不把整个请求复制给每条记录。
- [DEC-025](ARCHITECTURE.md#原始日志批量写入) 规定一个请求一个事务，无部分成功。仅确认本次全部 N 条元数据与正文提交后返回 `202 Accepted`，`accepted = persisted = N`。Redis 入队失败不撤销已提交记录。解析、投递仍是异步操作。
- 请求无法整批获得队列容量、写入依赖不可用或提交结果到期仍无法核实，返回 503 `DEPENDENCY_UNAVAILABLE`。提交结果未知时先按原 ID 集合查主库。503 或断连不能证明没有落库，重发可能重复。限流仍返回 429。

```json
{ "accepted": 3, "persisted": 3, "note": "accepted means persisted only; parsing and delivery are asynchronous" }
```

- 依次匹配端点和来源，再检查开关。未知、已替换或暂停端点的凭证，以及不可信来源或白名单不匹配，统一返回 404 `RESOURCE_NOT_FOUND`。通过上述检查后，租户或设备不可接入、接入总开关关闭返回 409 `DEVICE_DISABLED`。所需配置无法核实返回 503 `DEPENDENCY_UNAVAILABLE`，不使用旧缓存放行。入口提前拒绝超大请求可返回 413，限流返回 429 和 `Retry-After`。
- 不信任客户端自报的转发头或正文中的租户、设备和端点。按 [DEC-024](ARCHITECTURE.md#414-入站端点归属) 在 T1 内复核同一绑定与凭证。拒收不保存正文、不进隔离区、不入队。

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

**跨阶段验收**　以[隔离验收矩阵](TEST_PLAN.md#分阶段验收矩阵)为准。P1 验证租户与成员的授权、审计写入及数据库结果。P7 验证 `GET /audit-logs` 对租户与平台记录的可见范围。P1 不依赖该查询接口。

- 关联数据按具备真实来源的阶段补验。租户详情的设备数从 P2、事件量从相应事件落库阶段验证。P3 验证原始日志，P4 补验关联标准事件，P6 补验事件详情内的投递记录。缺少来源时不得以空列表代替隔离证据。
- P6 通过 `GET /deliveries` 验证租户筛选和显式越权，通过 `POST /deliveries/{deliveryId}/retry` 验证按 ID 的资源可见性、重试权限与审计。对照请求必须先证实目标资源真实存在且授权调用可成功。

> 每实现一组端点：把本节对应行的状态改为「已实现（commit xxx）」，并在响应示例处补真实样例。**示例必须是真实响应，不能手写"看起来对"的 JSON。**

---

## 11. 待决事项

本节待决项已全部定稿。`OPEN-010` 于 2026-12-15 转为 [DEC-026](ARCHITECTURE.md#事件列表分页)，见 §1.4、§6 和 §7。

> `OPEN-003` `OPEN-009` `OPEN-011` 已于 2026-12-08 定稿，转为 `ARCHITECTURE.md` 的 `DEC-006` `DEC-007` `DEC-008` `DEC-009`，同时落地到本文 §1.7 与 §2。本文档不再保留这三项。

---

## 变更记录

| 日期 | 版本 | 变更 |
|---|---|---|
| 2027-01-02 | V1.37 | 细化 GET /users 的分页、可见字段、响应示例和验证边界。 |
| 2027-01-02 | V1.36 | 明确首批权限依赖交付与拒绝时序，正式端点待验。 |
| 2027-01-02 | V1.35 | 明确首批授权路径的错误顺序与同一来源判权要求。 |
| 2027-01-01 | V1.34 | 明确校验次序、歧义字段和退出拒绝的审计要求。 |
| 2027-01-01 | V1.33 | 补充本人改密的密码条件与失效、失败和前端约定。 |
| 2027-01-01 | V1.32 | 明确退出时空 Cookie、重放、无效 Bearer 和必需审计边界。 |
| 2026-12-31 | V1.31 | 标注刷新服务返回值、重放审计前提与 HTTP 待验项。 |
| 2026-12-31 | V1.30 | 限定刷新族归属，并明确 Cookie 同步续期、清除及结果未知时的客户端义务。 |
| 2026-12-31 | V1.29 | 补充访问令牌服务与客户端联调边界。 |
| 2026-12-31 | V1.28 | §1.7、§2.2 区分已测登录服务和待联调的 HTTP 契约。 |
| 2026-12-30 | V1.27 | §2.6 区分离线首建和平台用户接口。 |
| 2026-12-30 | V1.26 | §2.2 区分登录审计服务与 HTTP 接口。 |
| 2026-12-26 | V1.25 | §1.2 说明协议拒绝与响应中断的实测行为 |
| 2026-12-24 | V1.24 | §1.2 区分应用启动失败与 HTTP 请求错误 |
| 2026-12-24 | V1.23 | §1.2 说明运行日志输出失败时的响应与追踪限制 |
| 2026-12-22 | V1.22 | §1.2 明确已登记的枚举错误详情和过滤失败时的通用 400 |
| 2026-12-22 | V1.21 | §1.2 补充通用 400 和 500 示例，沿用 §1.3 错误码和探针格式 |
| 2026-12-22 | V1.20 | §1 明确同一请求编号可对应多次独立追踪，探针响应格式不变 |
| 2026-12-20 | V1.19 | §1 落实请求 ID 校验和替换，明确同值重复也须替换。追踪 ID 和未处理异常待验 |
| 2026-12-20 | V1.18 | §9 按 DEC-018 从依赖状态生成固定详情，保留 200、503 和原有字段 |
| 2026-12-16 | V1.17 | DEC-029 明确只读隔离查询、处置字段及指标 |
| 2026-12-16 | V1.16 | DEC-028 明确发布预期、发布人、返回结果和异常重查 |
| 2026-12-16 | V1.15 | DEC-027 明确绑定历史查询、预期 ID 和回滚目标 |
| 2026-12-15 | V1.14 | DEC-026 确定事件列表游标、窗口、过滤和错误契约 |
| 2026-12-15 | V1.13 | DEC-025 说明批量配置、NDJSON 整体提交和过载响应 |
| 2026-12-14 | V1.12 | DEC-024 补齐协议声明、端口分配和 Webhook 拒收契约 |
| 2026-12-14 | V1.11 | DEC-023 补充 Syslog 目标示例、校验、测试和重试说明 |
| 2026-12-14 | V1.10 | DEC-022 统一目标汇总、尝试明细、重试版本与指标窗口 |
| 2026-12-14 | V1.9 | DEC-021 补充空预览、清理后查询和刷新失败契约 |
| 2026-12-14 | V1.8 | DEC-020 补充原始日志状态过滤、处理死信与安全错误字段，明确 202 的提交前提 |
| 2026-12-14 | V1.7 | DEC-018 统一请求 ID、成功与错误响应元数据、框架校验错误和就绪探针契约。待实现 |
| 2026-12-13 | V1.6 | DEC-016 新增平台解锁，约定受限登录、本人改密、旧令牌、成员移除与重新加入的成功及失败响应 |
| 2026-12-13 | V1.5 | P0.6-04 在 §10 区分审计写入与查询，列出跨阶段关联数据的验证时点。端点契约不变 |
| 2026-12-13 | V1.4 | DEC-015 限定凭证输入与签发渠道，补齐 Webhook 配置、试解析四段、脱敏预览和下游响应规则 |
| 2026-12-13 | V1.3 | DEC-014 逐端点登记作用域与审计，明确拒绝规则、跨租户事件查询、公共模板和报告导出 |
| 2026-12-08 | V1.2 | §2.3 补 `DEC-010` 服务端契约：轮转后旧 token 立即失效、**无宽限窗口**；`REFRESH_TOKEN_REUSED` 为终态不得重试；明确对客户端的单飞/互斥义务，链接 `adr/ADR-001` |
| 2026-12-08 | V1.1 | `OPEN-003/009/011` 定稿：§1.7 新增 Cookie 与 CSRF 约定；§2 重写为「身份、认证与访问」，登录不再在响应体返回 refresh token（改 HttpOnly Cookie），新增 refresh 五种失败语义、`/auth/change-password`、`/auth/logout-all`、用户管理 8 个端点、角色与租户成员 6 个端点；错误码表补 6 个认证/CSRF 码；待决仅剩 `OPEN-010` |
| 2026-12-08 | V1.0 | 首次建立：通用约定、错误码表、8 组管理端点、collector 接入端点、权限与租户范围标注、3 项待决 |
