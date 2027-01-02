# backend —— 管理 API

> 文档版本：V1.57
> 文档状态：部分实现
> 最后更新：2027-01-02
> 上级索引：[README](../README.md)　｜　设计：[ARCHITECTURE §3](../docs/ARCHITECTURE.md)　｜　接口：[API_SPEC](../docs/API_SPEC.md)　｜　表：[DATA_MODEL](../docs/DATA_MODEL.md)

已实现 FastAPI 探针、异步数据库与 Redis 基础配置、Alembic 空基线及首批业务表。`/api/v1` 暂无业务路由，P1 起逐步实现。

[P1-01](../docs/DEVELOPMENT_PLAN.md#下一轮开发交接) 已在 `0001` 后增加 [0002 用户与租户](migrations/versions/0002_users_tenants.py)。`app.models.register_models()` 注册完整元数据，Alembic 负责改库。直接导入基类仍可验证 P0 空基线。降至 `0001` 会删除两表及其数据。仅在独立空库完成[往返、约束、失败回滚与回收验证](../docs/TEST_PLAN.md#用户与租户迁移验证)。

[0003](migrations/versions/0003_roles_permissions.py) 追加角色与权限字典，退回 `0002` 会丢失两张字典表中的数据。[独立库已验证](../docs/TEST_PLAN.md#角色与权限迁移验证)角色范围、编码及资源动作组合唯一性、升降级和中断回滚。

[0004](migrations/versions/0004_role_associations.py) 创建 `user_roles` 和 `role_permissions`。退回 0003 会永久丢失关联数据。独立库已验证[联合主键与外键](../docs/TEST_PLAN.md#角色关联迁移验证)。外键只保证引用存在，后端仍须核验平台角色资格和操作权限。

[0005](migrations/versions/0005_tenant_members.py) 新增 `tenant_members`。独立 PostgreSQL 已验证[有效成员唯一和移除历史](../docs/TEST_PLAN.md#租户成员迁移验证)。降至 0004 会删除成员和历史记录。后续服务须按目标租户及 `removed_at IS NULL` 查有效关系，校验租户角色，重新加入时显式指定角色并创建新记录。成员接口判权、并发撤权、成员审计和登录接口待实现。

[0006](migrations/versions/0006_refresh_tokens.py) 创建 `refresh_tokens`。独立库已验证[摘要唯一、同用户同族引用和删除约束](../docs/TEST_PLAN.md#刷新令牌迁移验证)。降至 0005 会永久删除刷新记录与重放证据。普通登录已生成摘要和首条记录，轮转与重放整族撤销已在服务层实测，到期清理待实现。

[0007](migrations/versions/0007_audit_logs.py) 完成 P1-01 九表。独立库已验证[审计外键、结果、成功批次与索引](../docs/TEST_PLAN.md#审计日志迁移验证)。降至 0006 会永久丢失审计及批次证据。审计表不会自动记录操作。P7 才提供查询。

[P1-02 初始化](../scripts/README.md#预置权限初始化)通过[服务](app/services/role_seed.py)控制一次事务，[仓储](app/repositories/role_seed.py)只读写全局角色、权限与两者的映射。[真实库已核对](../docs/TEST_PLAN.md#预置权限验证)五角色的完整清单和冲突回滚。[首个管理员服务](app/services/bootstrap.py)在[独立库](../docs/TEST_PLAN.md#首个平台管理员验证)验证了空库首建、平台角色绑定、改密标记和审计。启动工具不提供恢复或改密。[首批请求范围](app/services/authorization.py#L218)已在[独立库](../docs/TEST_PLAN.md#请求级授权上下文验证)验证。

[权限依赖](app/api/v1/permissions.py)由服务器固定 Operation、会话工厂、签验密钥及异步业务函数 handle。只支持用户列表、租户详情及修改、成员修改四组方法和路径模板。端点只注入这一个 Depends 结果并原样返回，禁止额外参数校验、后置依赖或再次执行业务，以免提交后又因其他参数被拒。保留重复查询项，认证后解析原始 JSON，业务字段仍须在 handle 内校验。

handle(session, context, body) 仅使用本次事务和已核实范围，不自行提交、回滚或返回流。完成业务后构造成功 JSONResponse，拒绝时抛约定的 ScopeError。平台读取和两种修改与成功审计一起提交，失败处理见 [DEC-039](../docs/adr/ADR-003-tenant-authorization-context.md#首批权限依赖与审计)。原 request_scope 只提供内部判权，不可单独充当路由依赖。[验证](../docs/TEST_PLAN.md#权限依赖与审计验证)限临时测试入口，其中使用的合成回执仅验证依赖。业务回调未知异常与响应校验失败按 API §1.2 返回 500，存储、审计和提交确认故障仍为 503。

[用户列表路由](app/api/v1/users.py)由可信装配方直接在 create_app() 实例上调用 app.include_router(users_router(factory, secret))，已带完整路径 /api/v1/users。须使用应用的请求追踪上下文，不能再叠加 v1 前缀。默认应用尚未接入签验密钥和会话工厂，未对外启用。进程内[实测](../docs/TEST_PLAN.md#用户列表验证)使用真实列表和总数。[服务](app/services/users.py)优先使用本次已核实的目标，仅无目标且具备平台权限时查平台总表。[仓储](app/repositories/users.py)在同一条 SQL 内从可见用户集合分页并计数，响应按[白名单](app/schemas/users.py)构造。

[P1-15 登录审计](app/services/audit.py) 接收调用方的活动事务、内部判定结果和已定位账号编号。成功按编号读取用户名，拒绝不填操作人，未定位账号时目标也留空。[数据访问层](app/repositories/audit.py) 只追加并返回编号。调用方须在成功或预期拒绝时提交，写入错误须停止操作并回滚。已用[真实 PostgreSQL](../docs/TEST_PLAN.md#登录审计写入验证)验证提交前后及回滚。HTTP 错误映射与其他业务动作仍待接入。

[P1-03 登录服务](app/services/login.py)接收会话工厂、用户名和 SecretStr。先读快照并释放连接，在线程内核验，再由[仓储](app/repositories/login.py)按原编号和用户名锁定未删除用户。先看状态，再比较哈希与版本。拒绝结果正常提交。仅返回内部判定，Verified 携带用户编号、认证版本和改密标记，不能作为授权凭证。接入签发时在同一锁内完成必要写入，提交确认后才可发送响应。[实测](../docs/TEST_PLAN.md#登录凭证与锁定验证)含并发、回滚及提交后异常，该入口不发凭证。

P1-04 的 `login_with_access` 接收独立的 SecretBytes 密钥，锁内签发，提交成功后返回含 SecretStr 的 SignedIn。拒绝仅返回 LoginOutcome，故障抛 LoginUnavailable。每次 Bearer 请求由后端选定 Action，调用 [authenticate](app/services/access.py) 验签并[查当前账户](app/repositories/access.py)。Identity 只能标识来人和用途，后续仍须判权。禁止序列化内部对象、记录密钥或令牌。无 Cookie 退出动作仅供相应分支，有 Cookie 须先走 CSRF。[真实库结果](../docs/TEST_PLAN.md#访问令牌验证)限服务层，未接部署密钥、HTTP、限流或刷新端点。

P1-05 扩展同一 `login_with_access`。普通登录在用户锁内调用[首发服务](app/services/refresh.py)，把摘要、账号、新族号和起止时间交给[仓储](app/repositories/refresh.py)，登录审计同提交。受限返回的 `refresh_token` 为 None。只有确认成功后才允许把原文设置为 HttpOnly Cookie，禁止放入响应体。摘要冲突不覆盖，返回零行使登录回滚。[独立库实测](../docs/TEST_PLAN.md#刷新凭证首发验证)不含浏览器。

[P1-05、06 轮转](app/services/refresh.py)由未来的刷新端点在来源与 CSRF 检查后调用。传入会话工厂、SecretStr 凭证、SecretBytes 密钥、可信连接 IP 对象和明确观测的 UA。先锁用户再锁记录，确认提交后返回 Refreshed 或 Rejected，依赖故障抛 RefreshUnavailable。不得序列化凭证对象。重放时保留 rotated 历史，撤销同一用户同一族剩余凭证，与 [auth.refresh_replay 审计](../docs/adr/ADR-005-account-lifecycle-and-audit.md#刷新重放审计)同事务。[双连接验证](../docs/TEST_PLAN.md#刷新轮转与重放验证)已覆盖第五次错密竞争，本人改密竞争也已验证，重置和禁用待验。

[P1-07 本人改密](app/services/password_change.py)由未来的 /auth/change-password 调用。传入会话工厂、Bearer 和新旧密码（SecretStr）、服务端签验密钥（SecretBytes）。身份只取自令牌。释放读连接后在线程里核验旧值和计算新哈希，持用户锁重查令牌和快照。成功提交后返回 None，要求重新登录。失败抛固定码 PasswordChangeError，依赖失败不得自动重试。见[并发与回滚实测](../docs/TEST_PLAN.md#本人改密验证)。

[P1-05 退出当前登录](app/services/logout.py)使用 None 表示没有 refresh Cookie。空值仍走 Cookie 分支。来源和双提交结果只能由服务端入口计算，缺一即拒绝。入口还须提供可信连接 IP 与明确观测的 UA。无 Cookie 只核验退出用途的 Bearer，不撤销数据库凭证。退出完成返回 None，失败抛带固定码的 LogoutError。提交确认前不得向客户端报告成功。普通退出不变更认证版本。[真实库测试](../docs/TEST_PLAN.md#登出撤销验证)已覆盖轮转竞争、重复退出和双审计回滚。HTTP、Cookie 清除、CSRF 和退出所有设备尚未联验。

## V1 目标职责

模块化单体的 FastAPI 应用，提供 `/api/v1` 全部管理接口：认证、用户与角色、租户、设备、接入配置、解析模板、事件查询、下游目标、投递记录、指标、审计、报告。

## 边界（越界即错）

- 生产日志只由 Collector 接入。管理面可按 API_SPEC §5.1 试解析单次样例，不保存样例或原文。
- **不做解析**。解析在 `processor/`。
- **不发下游**。转发在 `dispatcher/`。
- 本服务可以读事件表用于展示，但不写 `normalized_events`（那是 Processor 的职责）。

## 目录

```
app/
├── main.py            # 应用入口、路由挂载、中间件、异常处理
├── api/errors.py      # 管理接口校验错误、服务器异常和已开始响应的中断处理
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

- P1 按 [ADR-003](../docs/adr/ADR-003-tenant-authorization-context.md) 逐请求校验有效成员或平台权限。租户业务 repository 只接收后端已验证范围，关联、分页、统计和写入同样受限。
- P3 至 P6 按 [DEC-026](../docs/ARCHITECTURE.md#事件列表分页) 在服务层验证查询范围与签名，在 repository 绑定时间和 UUID 边界。先按可见主记录判断续页，再加载明细。禁止查询隐藏正文来判断是否还有下一页。
- P4 按[绑定与回滚契约](../docs/API_SPEC.md#绑定与回滚契约)查询本设备历史。服务层复核权限与版本，在设备锁内比对预期 ID，原子关闭旧行、插入新行并写审计。发布操作不批量改绑。
- P4 按[发布契约](../docs/API_SPEC.md#模板发布契约)独立校验已保存配置，锁内复核授权、草稿 UUID 和当前发布版。结果未知时按本次审计 UUID 查证。事务内先替换旧版状态，再发布新版并写审计。服务端不信任编辑器结果，运行身份不得拥有模板表或迁移权限。
- P5 按[隔离区查询](../docs/API_SPEC.md#隔离区查询)逐请求授权、校验两种处置状态并过滤输出。无重跑、转发或更改处置状态的管理接口，P7 汇总时计入两种状态。
- `tenant_id` 只来自认证上下文，绝不来自请求体。
- 权限码判定与租户范围判定**两者都要**；跨租户时按目标租户重算权限，不能用 `/auth/me` 返回的并集。
- 按 API_SPEC §1.6 区分路径、查询和资源归属。管理请求体声明租户归属返回 400，显式越权返回 403，不可见资源返回 404。禁止默认首个租户或全量。
- 成员移除或角色变更提交后，新请求即使沿用旧令牌也必须重算。平台跨租户访问写审计，报告下载单独验导出权。 移除时保留历史，查询只取 `removed_at IS NULL` 的关系。重加须创建新 ID 并重新指定角色。
- 普通会话使用 access token 15 分钟（Bearer），refresh token 7 天（HttpOnly Cookie，库里只存 SHA-256 哈希，轮转 + 重放吊销），**不引入 Redis 黑名单**（`DEC-006`）。
- `/auth/refresh` 与携带 refresh Cookie 的 `/auth/logout` 必须通过来源与双提交 CSRF 校验。无 Cookie 的 Bearer 退出不执行 Cookie 撤销。
- 未来路由应调用[请求适配器](app/api/v1/csrf.py)的 refresh_request 和 logout_request，交给它原始 FastAPI Request 与服务端 Settings、数据库工厂、签验密钥、可信连接 IP 和观测到的 UA。退出另传服务端提取的 Bearer。禁止从参数接收校验结论或绕开适配器调用轮转服务。刷新来源或双提交失败抛 CsrfError，退出沿用 LogoutError。两者按固定码映射，审计故障优先。普通登录与刷新成功后另用 issue_csrf_token 生成新值。[校验实测](../docs/TEST_PLAN.md#请求来源与双提交验证)尚未覆盖生产路由、代理或 Set-Cookie。其余受保护的管理接口只认 `Authorization` 头。
- 管理 API 错误返回 `error.code`、安全 `message`、可选 `details` 和 `meta.requestId`。校验错误过滤输入，未知异常按 500 处理，不泄漏堆栈。
- 按 [ADR-004](../docs/adr/ADR-004-sensitive-data-boundary.md) 实施。初始和重置密码只写入，使用 Argon2id。仅成功登录、刷新按契约签发令牌，Webhook 凭证只存摘要。下游密钥加密，响应仅返回配置状态。
- 按 [ADR-005](../docs/adr/ADR-005-account-lifecycle-and-audit.md) 逐请求查 PostgreSQL 核对账户状态、用途和认证版本。首次及重置后只发受限 access，仅允许本人最小信息、改密、退出。改密、重置、禁用、锁定均递增版本并撤销全部有效 refresh。先锁用户再锁刷新记录，保留轮转历史。
- P1-01 建审计表，P1-15 验证写入，再接 P1-03 登录。第五次连续登录密码错误须先提交计数、锁定、撤销与失败审计，再返回 401。业务异常回滚后另记失败，必需审计不可用返回 503。解锁限其他有权限的平台管理员，受控恢复另须授权、独立复核和审计。
- [DEC-021](../docs/DATA_MODEL.md#清理顺序) 先锁用户再复核令牌家族，最晚过期满 7 天才可整族清理。事件查询以元数据为主，正文按需关联，过期后禁止通过搜索、计数或报告透露原文。维护授权独立于 API，成功审计与删除同事务。
- 先授权，再按允许字段生成最多 512 字符的安全预览。禁止直接返回 ORM 全记录、原始异常、完整请求路径和敏感输入。无法安全处理时隐藏。运行日志禁止复制预览原文。
- 时间统一 UTC `timestamptz`。

**设备登记（P2，待实现）。** 按 [DEC-024](../docs/API_SPEC.md#41-接入端点管理) 先核验路径租户与权限，再按部署许可集合分配端口。用数据库唯一约束处理并发争用，自动分配可在保存点回滚后换候选。设备、端点、接入配置与成功审计原子提交。停用保留绑定，配置写入和 Collector 复核使用[相同锁序](../docs/ARCHITECTURE.md#414-入站端点归属)。登记不触发网络监听。

[DEC-025](../docs/API_SPEC.md#批量参数) 在接入配置接口校验 `batchSize`。1 至 100 只控制 Syslog，省略保留、null 恢复默认值。设备仅登记 HTTP 时拒绝该字段。管理面不缓存原始日志或代替 Collector 写入。


**投递（DEC-022，待实现）。** P6 按[手动重试契约](../docs/API_SPEC.md#手动重试契约)复核租户、角色、投递版本及目标版本。成功审计与排期一起提交后返回 202，发送由 Dispatcher 负责。事件状态和分目标计数同一快照读取，投递明细另验读取权。P7 按投递记录创建时间算分母，不按尝试次数累加。

[Syslog 目标配置](../docs/API_SPEC.md#syslog-目标配置)只允许 JSON。服务端校验租户、允许的地址与端口、配置版本、长度和超时，拒绝凭证及额外配置。API 不拼装或转发生产报文。P6-07 的合成测试须区别于真实投递，响应不得宣称 UDP 对端已收到。

## 运行日志与异常（[ADR-007](../docs/adr/ADR-007-safe-logging-and-errors.md)，部分实现）

- [HTTP 入口](app/main.py)按 [API_SPEC §1](../docs/API_SPEC.md#1-通用约定) 只接受单个合法编号。缺失、重复或非法时生成 UUID，使用响应头 `X-Request-Id` 返回实际编号。跨域预检和常规响应已通过[进程内测试](../docs/TEST_PLAN.md#请求编号验证)。
- 同一编号的两次请求各有独立的 `trace_id`，响应发完或中断后恢复原上下文。独立工作使用 [`with trace_context()`](app/core/logging.py)，脱离请求的异步任务创建时还要传 `context=Context()`，以免继承请求信息。见[追踪隔离验证](../docs/TEST_PLAN.md#请求追踪隔离验证)。
- [错误处理](app/api/errors.py)已验证 `/api/v1` 参数或请求体校验失败返回 400，未知异常及响应模型校验失败返回 500。错误体包含稳定错误码、安全说明与请求编号。仅请求体顶层 `deviceType` 的枚举错误可附固定字段和原因码。筛选详情出错时返回通用 400。测试使用临时路由，实际业务错误随各模块实现，见[验证范围](../docs/TEST_PLAN.md#管理接口错误验证)。
- 在 [logging.py](app/core/logging.py) 为服务登记固定操作名。启停操作仅输出时间、级别、服务、操作和可用的上下文编号。500 日志另含固定错误码和状态码，响应发送中断单独记录。JSON 与控制台共用筛选规则。未登记的操作、位置参数和渲染异常会产生固定的 `log_sanitization_failed` 记录，见[字段测试](../docs/TEST_PLAN.md#日志字段过滤验证)。生成备用记录时不重试失败的编号读取，见[故障验证](../docs/TEST_PLAN.md#过滤失败验证)。
- `GET /healthz` 只确认 FastAPI 能响应。[`GET /readyz`](app/api/health.py) 还要检查 PostgreSQL 和 Redis，两者都正常才返回 200，任一不可用返回 503。每项 `detail` 仅为 `ok` 或 `unavailable`。已通过[合成故障单测](../docs/TEST_PLAN.md#就绪探针单元验证)，真实故障留到 07。
- [标准日志与输出故障](../docs/TEST_PLAN.md#日志输出验证)已在进程内验证。初始化会接管根日志和现有 httpx、httpcore 日志器，普通请求在 DEBUG 只显示固定类别。用 `app.core.logging.log_output_failures()` 读取进程内累计次数。短写、刷新失败或异步移交失败只计数，不重放。
- [启停验证](../docs/TEST_PLAN.md#独立进程启停验证)覆盖 Uvicorn 直接加载 `app.main:app`。出现 `backend: startup_failed` 时，先检查环境值、文件编码与日志级别。若已进入启动阶段，再检查数据库和 Redis 地址格式。关闭失败显示 `backend: shutdown_failed`。排查时不要粘贴原始配置。成功启动不证明依赖可达，仍要检查 `/readyz`。
- [HTTP 输出验证](../docs/TEST_PLAN.md#http-输出验证)覆盖 Uvicorn 的 httptools 与 h11。默认 INFO 下，`http_response_started` 表示开始发送响应。看到 200 时仍要按请求编号和追踪编号查找 `api_response_interrupted`。解析失败可能只有 `http_invalid_request`，此时没有应用请求编号。
- 保持默认的生命周期与访问日志开启。出现 `http_logging_unavailable` 时检查是否误传 `--lifespan off`，恢复正常启动后再复验。`--no-access-log` 会让访问记录缺失。
- 部署端口、代理、驱动及重载父进程待验。禁止原始异常、SQL 及参数或调试页。运行日志失败不改变业务结果，必需审计失败遵守 ADR-005。验收见 [TC-LOG](../docs/TEST_PLAN.md#日志与异常安全验收)。

## 数据库凭证

[应用配置](app/core/config.py)使用 `APP_DB_USER`、`APP_DB_PASSWORD`、`APP_DB_NAME` 和 `APP_DB_HOST`。不带密码时可以创建引擎，实际建连会在驱动执行前停止。仅独立进程可用单独的 `DATABASE_URL` 替代整组字段，连接使用 postgresql+asyncpg，明确角色、主机和库名，不带查询参数。旧版含初始化字段的开发文件须按[配置说明](../README.md#快速开始)拆分。应用不接受继承的 PGUSER、PGPASSWORD、PGPASSFILE 和迁移凭证。

[在线迁移](migrations/env.py)只使用独立的 `MIGRATION_DATABASE_URL`，读取失败、连接失败或迁移异常只报告固定失败原因。对照核验目标、身份及修订后再决定如何恢复，不盲目重试。角色名检查不能替代实际权限复核。见[受控验证](../docs/TEST_PLAN.md#开发凭证验证)。

## 数据库测试（已验证独立实例分权）

三条[只读探活](tests/integration/test_dependencies.py)先经过 [probe_settings](tests/conftest.py)，由 [load_probe_settings](tests/probe_target.py) 比对本次清单和独立登记。未启用时跳过，开启后缺少任一目标、身份不符或配置冲突时在初始化前失败。格式与命令见 [TEST_PLAN §8.1](../docs/TEST_PLAN.md#81-后端pytest)。

按[测试库分权](../docs/adr/ADR-006-test-database-isolation.md#测试库分权)先核对显式目标，禁止用 `get_settings()` 的开发默认值或普通 `.env` 补缺。连接池重建和配置切换后复核实际身份，应用进程不得取得管理或迁移凭证。

[连接池检查](tests/pg_identity.py)在每次取出实际连接时复核实例、库名与 OID、所有者、登录与当前角色、schema 和有效权限。探活登记新增 `cluster_name`、`database_oid`、`database_owner`、`schema_name`，旧文件需按独立登记补齐。另用 [TC-DB-002](tests/integration/test_pg_identity.py) 验证临时实例，显式指定受信任的 PostgreSQL 16 `--pg-bin`，无需 Redis。

[模式 A 夹具](tests/pg_transaction.py)已验证正常与异常退出时的外层回滚、同一请求两次提交后的可见性，以及主键冲突后的保存点回滚与会话恢复，见[事务集成测试](tests/integration/test_pg_transaction.py)。外层事务提前结束、其他连接的写入已提交或退出时仍持有写锁，都会导致夹具报错并停用本次分配。

[模式 B 事务测试](tests/integration/test_pg_commit.py)每例新建临时库。两条连接分别写入、提交或回滚，第三条连接每次用新事务读取。已验证两种执行顺序，以及插入同一主键时锁释放后继续、超时后整笔回滚。单独运行命令见 [TEST_PLAN §8.1](../docs/TEST_PLAN.md#81-后端pytest)。

[并行隔离测试](tests/integration/test_pg_parallel.py)由 Pytest 启动两个独立进程，各自创建一个临时 PostgreSQL 实例。两组相同主键可以同时写入，交换写入和回收顺序后仍各自独立。测试需要同时运行两个本机实例，复跑方式见 [TEST_PLAN §8.1](../docs/TEST_PLAN.md#81-后端pytest)。

[回收故障测试](tests/integration/test_pg_cleanup.py)在一次性实例核对登记、库身份、占用连接和对照库。资源管理进程仍在时可复核应用子进程中断或管理连接断开后的结果。管理进程退出后不要按目录前缀清理，按 [ADR-006](../docs/adr/ADR-006-test-database-isolation.md#运行前与清理前的保护) 保留登记并核实归属。

按 [ADR-006](../docs/adr/ADR-006-test-database-isolation.md) 选择事务模式。常规写入由夹具管理外层事务，应用会话绑定同一连接并使用保存点。需要验证审计提交、锁竞争或跨连接可见性时使用每例独立库。迁移验证另用独立空库。退出时恢复依赖覆盖并释放连接，清理前复核归属。验收与报告见 [TEST_PLAN §3.9](../docs/TEST_PLAN.md#数据库隔离验收) 和 §8.1。

按[后端分层覆盖率](../docs/TEST_PLAN.md#后端分层覆盖率)分别运行单元和独立 PostgreSQL 测试。`tmp/coverage/unit/` 与 `tmp/coverage/integration/` 各自保存原始数据、`term-missing.txt` 和 `coverage.xml`，仅供本机复核。报告保留三个数据面进程入口，三条联合探活留到 07。

### P0 真实服务验收（待运行）

P8 开头按[分版本验证](../docs/TEST_PLAN.md#分版本验证)恢复本节，业务功能的真实依赖测试仍随各任务进行。

[现有 HTTP 客户端](tests/conftest.py) 使用 `ASGITransport`，不监听端口，也不触发 lifespan。第三条探活自行初始化数据库与 Redis。按 [TC-ENV-002~003](../docs/TEST_PLAN.md#环境与代理用例) 先查三条测试的执行节点，再用独立网络客户端访问 8000 上的 `/healthz` 与 `/readyz`。另按 TC-LOG-011 验证依赖失效、超时、恢复及安全输出。

迁移按[独立迁移验证](../docs/TEST_PLAN.md#独立迁移验证)单独使用 C 库和专用身份。探活前重新核对应用实际目标，禁止沿用迁移身份。Redis 只读探活无需清库。

## 待实现清单

见 [DEVELOPMENT_PLAN](../docs/DEVELOPMENT_PLAN.md) 的 P0-02~P0-05、P1~P7。

## 变更记录

- 2027-01-02 · V1.57 · 说明用户列表路由的装配、投影和分页。

- 2027-01-02 · V1.56 · 记录首批权限依赖调用约束与事务责任。

- 2027-01-02 · V1.55 · 说明请求范围的调用方、事务寿命和未验边界。

- 2027-01-01 · V1.54 · 列出刷新与退出请求适配器、配置来源和调用边界。

- 2027-01-01 · V1.53 · 说明改密调用方、持锁复核、错误与事务边界。

- 2027-01-01 · V1.52 · 说明当前登录退出服务的调用前提、失败和并发边界。

- 2026-12-31 · V1.51 · 登记轮转服务调用前提、同族撤销和重放审计。

- 2026-12-31 · V1.50 · 说明刷新凭证链首写入、冲突回滚及后续轮转范围。

- 2026-12-31 · V1.49 · 登记 P1-04 签发、认证和受限操作边界。

- 2026-12-31 · V1.48 · 说明登录服务的输入、锁序、拒绝提交和待验接口。

- 2026-12-30 · V1.47 · 登记安全首建事务及权限边界。

- 2026-12-30 · V1.46 · 登记权限初始化服务及实际判权边界。

- 2026-12-30 · V1.45 · 登记登录审计的调用边界和真实提交结果。

- 2026-12-29 · V1.44 · 登记 0007 建表证据，区分数据库写入和审计服务。

- 2026-12-29 · V1.43 · 同步刷新记录的约束与服务层边界。

- 2026-12-29 · V1.42 · 同步成员表的数据库约束及服务层待验边界。

- 2026-12-28 · V1.41 · 同步关联表约束、授权边界和回退风险。

- 2026-12-28 · V1.40 · 同步 0003 字典表验证和角色关联的实施边界。

- 2026-12-28 · V1.39 · 记录 P1-01 两表、显式注册入口与回退风险。

- 2026-12-27 · V1.38 · 同步 P1-01 首批模型和部署补验安排。
- 2026-12-26 · V1.37 · 区分应用与迁移配置、禁止隐式密码回退。
- 2026-12-26 · V1.36 · 登记 HTTP 排障提示和配置限制。
- 2026-12-24 · V1.35 · 登记启停失败的安全提示、排查顺序和验证范围。
- 2026-12-24 · V1.34 · 记录输出失败计数的读取方式和标准日志保护。
- 2026-12-22 · V1.33 · 记录允许的校验错误详情和过滤失败时的处理。
- 2026-12-22 · V1.32 · 记录管理接口 400、500 和应用日志实测边界。
- 2026-12-22 · V1.31 · 补记 structlog 允许字段和失败记录。
- 2026-12-22 · V1.30 · 说明 HTTP 追踪周期和后台任务的显式隔离。
- 2026-12-20 · V1.29 · 更新请求 ID 校验、跨域响应和未验范围。
- 2026-12-20 · V1.28 · 区分存活和就绪，说明探针详情限制及验证范围。
- 2026-12-20 · V1.27 · 补充后端分层报告入口和范围。
- 2026-12-20 · V1.26 · 增加回收故障测试与管理进程中断时的限制。
- 2026-12-19 · V1.25 · 增加并行隔离测试入口及运行条件。
- 2026-12-19 · V1.24 · 更新模式 B 主键竞争与等待超时的实测范围。
- 2026-12-19 · V1.23 · 增加模式 B 提交对照的运行入口。
- 2026-12-19 · V1.22 · 增加模式 A 事务越界后的停用说明。
- 2026-12-19 · V1.21 · 更新模式 A 主键冲突后的恢复验证。
- 2026-12-18 · V1.20 · 增加模式 A 会话主动提交与外层回滚的验证。
- 2026-12-18 · V1.19 · 接入模式 A 基础回滚测试。
- 2026-12-18 · V1.18 · 接入取连接时的只读复核，新增本机分权集成测试。
- 2026-12-18 · V1.17 · 三条探活接入建连前检查。

- 2026-12-16 · V1.16 · 明确测试目标来源和角色核验。
- 2026-12-16 · V1.15 · DEC-029 明确只读查询与隔离统计。
- 2026-12-16 · V1.14 · DEC-028 独立校验已保存规则和发布前提。
- 2026-12-16 · V1.13 · DEC-027 登记设备绑定查询与切换事务。
- 2026-12-15 · V1.12 · DEC-026 登记后端分页职责。
- 2026-12-15 · V1.11 · DEC-025 补充接入批量参数校验。
- 2026-12-14 · V1.10 · DEC-024 明确端点分配、事务与冲突处理。
- 2026-12-14 · V1.9 · DEC-023 明确 Syslog 配置校验和测试边界。
- 2026-12-14 · V1.8 · DEC-022 明确重试排期与服务端判权。
- 2026-12-14 · V1.7 · DEC-021 明确维护审计与查询期限。
- 2026-12-14 · V1.6 · P0.6-07 说明进程内探活、真实端口与独立迁移的证据边界。
- 2026-12-14 · V1.5 · P0.6-06-B 明确 ID、校验异常、探针和独立日志出口的设计要求。
- 2026-12-13 · V1.4 · P0.6-06-A 区分现有探活与待实现的数据库测试模式。
- 2026-12-13 · V1.3 · P0.6-05 补充审计依赖、账户状态与成员历史约束。
- 2026-12-13 · V1.2 · P0.6-03 明确管理接口和日志输出边界。
