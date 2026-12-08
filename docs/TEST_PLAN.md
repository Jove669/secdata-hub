# SecData Hub 测试规范与验收

> 文档版本：V1.4
> 文档状态：**部分执行**（P0 单测 14 passed / 3 skipped；业务用例 0 条）
> 最后更新：2026-12-08
> 上级索引：[INDEX.md](INDEX.md)　｜　要求来源：[PRODUCT_PLAN.md](PRODUCT_PLAN.md) 第 14 章　｜　关键行为：[ARCHITECTURE.md](ARCHITECTURE.md) §5–6

**这张表存在的意义**：本项目的可靠性和性能结论只能来自这里记录的真实执行结果。**没有执行记录的数字一律不得写入 README、简历、方案文档。** 未执行的用例保持 ⬜ 状态，不允许凭印象勾选。

---

## 1. 测试分层

| 层 | 范围 | 运行器 | 依赖 | 目标速度 | 位置 |
|---|---|---|---|---|---|
| 后端单元测试 | 解析器、映射、校验、退避计算、错误分类、权限判定、状态机 | **Pytest** | 无外部依赖 | 全部 < 10s | `*/tests/unit/` |
| 后端集成测试 | FastAPI + PG、Collector + PG、Redis Streams 生产消费、Dispatcher + 模拟下游 | **Pytest** | 真实 PG / Redis | < 2min | `*/tests/integration/` |
| 接口端到端（无浏览器） | 创建租户→投递全链路（直接用 HTTP/Redis，不经 UI） | **Pytest** | docker compose 全栈 | < 5min | `backend/tests/e2e/` |
| 前端单元测试 | 纯逻辑：世代复核、重试上限、错误码映射、消息编解码 | **Vitest** | 无浏览器 | < 10s | `frontend/src/**/*.spec.ts` |
| 前端 E2E（真实浏览器） | 登录/刷新真实流程、多标签并发刷新、Cookie 实际属性、降级路径 | **Playwright（Chromium）** | docker compose + 前端 + 真浏览器 | < 5min | `frontend/e2e/` |
| 故障演练 | 崩溃、依赖不可用、重复投递、超长输入 | 人工 + 脚本 | 可注入故障的环境 | 人工 | `scripts/drills/` |
| 性能测试 | 吞吐、延迟、积压恢复 | 脚本 | 独立环境，避免与开发共享 | 人工 | `scripts/perf/` |

**运行器分工（`DEC-011` / [ADR-002](adr/ADR-002-playwright-browser-e2e.md)）**：Pytest 负责后端全部测试，**Playwright 不替代 Pytest**；Vitest 只测纯逻辑，不承担跨标签验收；Playwright 只测前端 E2E，不重复后端业务逻辑。

**禁止**：用 mock 返回值冒充集成测试；用单元测试覆盖率掩盖未验证的链路行为；**用 Mock 掉 Web Locks / BroadcastChannel 的单元测试冒充 `TC-AUTH-026~030` 与 A5/A6 的验收**。

---

## 2. 测试环境与数据

| 项 | 约定 |
|---|---|
| 集成测试数据库 | 独立 schema 或独立库，**每个用例事务回滚**，不污染开发库 |
| Redis | 独立 DB index（如 `db=15`），用例前后 `FLUSHDB` |
| 租户夹具 | 固定两个租户 `t-a` / `t-b`，每租户至少 1 用户、1 设备、1 模板、1 目标 |
| 样例日志 | `sample-data/` 内按设备类型分目录：合法、边界、坏格式三类 |
| 时间 | 用可注入的 `now()` 包装，禁止在断言里依赖真实时间差 |
| 随机性 | 固定 seed，用例可重复 |
| 浏览器（E2E） | **V1 只要求 Chromium**；E2E 用例**必须在同一个 `browserContext` 内开多个 `page`**（不同 context 的 Cookie/Web Locks 隔离，会假通过），见 ADR-002 §2.1 |
| E2E 失败证据 | 失败时保留 trace + screenshot（`trace: 'on-first-retry'`），否则并发时序问题无法复盘 |

---

## 3. 用例矩阵

编号规则：`TC-<模块>-<序号>`。状态：⬜ 未写　🟨 已写未跑　🟩 已跑通过　🔴 已跑失败。

### 3.1 认证与权限 `TC-AUTH`（编码 `DEC-006` `DEC-007` `DEC-008`）

| ID | 用例 | 期望 | 状态 |
|---|---|---|---|
| TC-AUTH-001 | 正确用户名密码登录 | 200，返回 access（15 分钟），`Set-Cookie` 含 refresh + csrf，响应体**不含** refresh | ⬜ |
| TC-AUTH-002 | 错误密码 | 401 `AUTH_INVALID_CREDENTIALS`，不泄露用户是否存在 | ⬜ |
| TC-AUTH-003 | 禁用用户登录 | 403 `ACCOUNT_LOCKED` | ⬜ |
| TC-AUTH-004 | 连续失败达阈值 | 账户锁定 + 撤销其全部 refresh + 写审计 | ⬜ |
| TC-AUTH-005 | 过期 access token | 401 `AUTH_TOKEN_EXPIRED` | ⬜ |
| TC-AUTH-006 | 有效 refresh 换新 token | 200 + 新 access；旧 refresh 记录 `revoked_reason='rotated'`；新记录 `family_id` 不变 | ⬜ |
| TC-AUTH-007 | 用已轮转的旧 refresh 再次刷新（**重放**） | 401 `REFRESH_TOKEN_REUSED`；该 `family_id` 全部 token 被撤销；写 `auth.refresh_replay` 审计 | ⬜ |
| TC-AUTH-008 | 登出后使用该 refresh | 401 `REFRESH_TOKEN_REVOKED`，Cookie 被清除 | ⬜ |
| TC-AUTH-009 | 登出后使用原 access token | 在 15 分钟窗口内**仍可用**（`DEC-006` 已知限制，断言"确实仍可用"以固化文档口径） | ⬜ |
| TC-AUTH-010 | 改密后旧 refresh 刷新 | 401 `REFRESH_TOKEN_REVOKED`；`revoked_reason='password_change'` | ⬜ |
| TC-AUTH-011 | 管理员禁用用户后其会话 | 该用户全部 refresh 撤销；已签发 access 至多 15 分钟内失效 | ⬜ |
| TC-AUTH-012 | Cookie 属性 | `HttpOnly` 为真、`SameSite=Lax`、`Path=/api/v1/auth`、生产环境 `Secure` 为真、JS 读不到 refresh | ⬜ |
| TC-AUTH-013 | `/auth/refresh` 缺 `X-CSRF-Token` | 403 `CSRF_TOKEN_INVALID` | ⬜ |
| TC-AUTH-014 | `/auth/refresh` CSRF 头与 Cookie 不一致 | 403 `CSRF_TOKEN_INVALID` | ⬜ |
| TC-AUTH-015 | 恶意 `Origin` 调 `/auth/refresh` | 403 `CSRF_TOKEN_INVALID`（Origin 校验生效） | ⬜ |
| TC-AUTH-016 | 用 Cookie 代替 Bearer 调业务接口 | 401 `AUTH_REQUIRED`（只认 Authorization 头） | ⬜ |
| TC-AUTH-017 | 无权限码访问受保护接口 | 403 `AUTHZ_FORBIDDEN` | ⬜ |
| TC-AUTH-018 | 篡改 JWT 载荷（改 tenantId / isPlatformAdmin） | 401/403，**绝不因载荷改了就给权限** | ⬜ |
| TC-AUTH-019 | 请求体伪造 tenantId | 被忽略或拒绝，以认证上下文为准 | ⬜ |
| TC-AUTH-020 | 最后一个平台管理员被禁用/降级 | 409 `LAST_ADMIN_PROTECTED` | ⬜ |
| TC-AUTH-021 | 把 `platform_admin` 塞进租户成员 roleCode | 400 `VALIDATION_ERROR` | ⬜ |
| TC-AUTH-022 | 同一用户在不同租户不同角色 | `/auth/me` 的并集权限不直接决定访问；按目标租户重算（A 租户只读、B 租户可写需分别验证） | ⬜ |

**前端会话协调（`DEC-010` / [ADR-001](adr/ADR-001-refresh-single-flight.md)）**

分工：`023/024/025/031` 可由 Pytest（接口层）+ Vitest（纯逻辑）覆盖；**`026~030` 必须由 Playwright 在 Chromium 真实浏览器中执行**，且必须**同一 `browserContext` 开多个 `page`**——开两个 context 会因 Cookie / Web Locks 隔离而假通过（[ADR-002](adr/ADR-002-playwright-browser-e2e.md) §2.1）。不接受 mock 掉 `navigator.locks` / `BroadcastChannel` 就宣布通过。

| ID | 用例 | 期望 | 状态 |
|---|---|---|---|
| TC-AUTH-023 | 同标签页 5 个请求同时 401 | 只产生 **1 次** `/auth/refresh` 网络请求；5 个请求各自重放一次并成功 | ⬜ |
| TC-AUTH-024 | 刷新成功后重放原请求 | 重放**至多一次**；重放仍 401 → 登出，不进入刷新循环 | ⬜ |
| TC-AUTH-025 | 刷新失败（`REVOKED`） | 所有等待请求终止、清空会话、跳登录页；不重试、不循环 | ⬜ |
| TC-AUTH-026 | 两个标签页同时触发刷新（Web Locks 可用） | 全程只产生 **1 次** 刷新请求；后获锁的标签复用广播结果 | ⬜ |
| TC-AUTH-027 | 跨标签复用后的令牌 | 另一标签的 access token 已被更新为广播的新值，后续请求携带新 token；**不产生额外轮转**（可通过 `refresh_tokens` 行数断言） | ⬜ |
| TC-AUTH-028 | 一个标签页登出 | 其它标签收到广播后清空会话并跳登录，**不再自行刷新** | ⬜ |
| TC-AUTH-029 | 无 Web Locks（模拟 `navigator.locks` 缺失）、有 BroadcastChannel | 走软锁降级：意向广播 + 抖动 + 世代复核生效；运行时输出降级日志；大多数场景仍只刷新一次 | ⬜ |
| TC-AUTH-030 | Web Locks 与 BroadcastChannel 均缺失 | 仅同标签单飞 + 抖动；有明确告警上报；**不宣称多标签安全**，冲突时按 `REUSED` 正常登出 | ⬜ |
| TC-AUTH-031 | **无宽限窗口**（服务端严格性） | 轮转后立刻用旧 token 再刷一次 → 必失败；断言服务端代码/配置中不存在 grace/宽限相关参数 | ⬜ |
| TC-AUTH-032 | 刷新过程中断网 / 关闭标签 | 不残留永久 loading；释放锁后下次操作可重试；其它标签不受影响 | ⬜ |

### 3.2 租户隔离负向测试 `TC-TEN`（P1 必须全绿，否则不得进入 P2）

| ID | 用例 | 期望 |
|---|---|---|
| TC-TEN-001 | A 租户用户 GET B 租户详情 | 403 `TENANT_SCOPE_DENIED` 或 404 |
| TC-TEN-002 | A 用户 GET B 的设备 / 事件 / 投递记录 | 403/404，且响应体不含任何 B 的数据片段 |
| TC-TEN-003 | A 用户在路径用 B 的 tenantId 创建设备 | 403 |
| TC-TEN-004 | A 用户把设备绑定到 B 的模板 | 403/409（跨租户引用被拒） |
| TC-TEN-005 | 列表接口不传 tenantId | 只返回自身可见范围，不返回全量 |
| TC-TEN-006 | SQL 层构造跨租户 join（直接调 repository） | 复合 FK 或显式条件阻断，单元测试覆盖 |
| TC-TEN-007 | 平台管理员跨租户访问 | 允许，但写审计 |
| TC-TEN-008 | 租户停用后其用户访问 | 按设计拒绝或只读，行为一致且可解释 |

### 3.3 接入与 framing `TC-COL`

| ID | 用例 | 期望 |
|---|---|---|
| TC-COL-001 | UDP 单条正常日志 | 落库 1 条，`protocol=syslog_udp` |
| TC-COL-002 | UDP 超长（> max） | 计数丢弃 + 指标 +1，不落库 |
| TC-COL-003 | TCP 一条完整消息 | 落库 1 条 |
| TC-COL-004 | TCP 半包（分两次 write） | 正确拼成 1 条，不重复不丢 |
| TC-COL-005 | TCP 粘包（一次 write 多条） | 拆成 N 条，数量精确 |
| TC-COL-006 | TCP 连接中途关闭且有残留 | 按配置策略处理并记录，不静默丢弃 |
| TC-COL-007 | octet-counting 模式 | 按长度前缀正确切分 |
| TC-COL-008 | HTTP Webhook 正常 | 202，`persisted` 数量正确 |
| TC-COL-009 | HTTP 超 body 上限 | 413 |
| TC-COL-010 | 未知 path token | 404，不落库 |
| TC-COL-011 | 未登记来源 IP | 按 `OPEN-001` 定稿行为（拒收/隔离），**不得默认归属** |
| TC-COL-012 | 停用设备发日志 | 拒收 + 计数，不落库 |
| TC-COL-013 | 队列满时的背压 | TCP 停止读取或 UDP 丢弃并计数，无内存暴涨 |
| TC-COL-014 | 并发 100 连接 | 全部正常处理，无连接泄漏（检查 fd 数） |

### 3.4 解析与模板 `TC-PAR`

| ID | 用例 | 期望 |
|---|---|---|
| TC-PAR-001 | JSON 合法输入 | 字段正确映射 |
| TC-PAR-002 | JSON 语法错 | `PARSE_JSON_INVALID`，进隔离，`retryable=false` |
| TC-PAR-003 | KV 正常 | 键值全部解析 |
| TC-PAR-004 | KV 空串/异常分隔 | 明确错误码，不抛未捕获异常 |
| TC-PAR-005 | Syslog RFC3164 / RFC5424 | 头部字段解析正确；不合规头报 `PARSE_SYSLOG_MALFORMED` |
| TC-PAR-006 | 类型转换失败（port="abc"） | `MAP_FIELD_TYPE`，隔离，原值保留在 `event_data` |
| TC-PAR-007 | 必填字段缺失 | `MAP_REQUIRED_MISSING`，隔离 |
| TC-PAR-008 | 枚举值非法 | `SCHEMA_ENUM_INVALID`，隔离 |
| TC-PAR-009 | 未映射字段 | 全部保留在 `event_data`，不丢 |
| TC-PAR-010 | 无事件时间 | 用 `received_at` 兜底且 `event_time_source=fallback_received_at` |
| TC-PAR-011 | 模板测试接口 | 返回四段结构，**不写库** |
| TC-PAR-012 | 已发布版本被修改 | 拒绝（`OPEN-007` 定稿后断言实现方式） |
| TC-PAR-013 | 发布新版本 | 旧版本 → `superseded`，设备绑定不变 |
| TC-PAR-014 | 回滚绑定 | 绑定指向历史版本，历史版本内容不变 |
| TC-PAR-015 | 正则灾难性回溯输入 | 有超时/长度保护，不卡死进程 |
| TC-PAR-016 | 一条原始日志只产出一条事件 | 重复处理时被唯一约束拦下，返回已存在而非报错 |

### 3.5 消息可靠性 `TC-MQ`（本项目最关键）

| ID | 用例 | 期望 |
|---|---|---|
| TC-MQ-001 | 正常生产消费 | 事件生成，raw 状态 `normalized`，消息已 ACK |
| TC-MQ-002 | 消费中 kill -9 | 消息留在 Pending，重启后被认领并处理 |
| TC-MQ-003 | Pending 超阈值认领 | `XAUTOCLAIM` 生效，不重复产生事件 |
| TC-MQ-004 | 同一消息投递两次 | 第二次走"终态直接 ACK"，事件数仍为 1 |
| TC-MQ-005 | 正常入队 + 补偿扫描撞车 | 条件更新/行锁保证只有一个 worker 处理 |
| TC-MQ-006 | 入队失败（Redis 挂） | 原始日志保留 `raw_persisted`，Redis 恢复后扫描补投 |
| TC-MQ-007 | Redis 重启（AOF 恢复） | 未 ACK 消息可恢复；已 ACK 不重放（除非配置导致，需记录观察） |
| TC-MQ-008 | 失败超最大次数 | 进隔离或死信，不无限重试 |
| TC-MQ-009 | 消费组多实例 | 消息不重复分发给两个消费者（同组内） |
| TC-MQ-010 | 优雅退出（SIGTERM） | 处理完当前批再退出，不中途丢弃 |
| TC-MQ-011 | 数据库不可用 | 不 ACK，退避重启，恢复后继续 |
| TC-MQ-012 | 积压 10 万条后恢复 | 积压下降，最终收敛，无内存泄漏 |

### 3.6 下游投递 `TC-DLV`

| ID | 用例 | 期望 |
|---|---|---|
| TC-DLV-001 | HTTP 下游 200 | `delivered`，`attempts=1` |
| TC-DLV-002 | 下游 500 | `retrying`，`next_attempt_at` 按退避计算 |
| TC-DLV-003 | 下游 401/403 | 判定不可恢复 → 死信 + 明确错误码，不无限重试 |
| TC-DLV-004 | 下游超时 | `retrying`，`DELIVERY_TIMEOUT` |
| TC-DLV-005 | 下游连接拒绝 | `retrying`，`DELIVERY_CONN_REFUSED` |
| TC-DLV-006 | 超最大次数 | `dead_letter` |
| TC-DLV-007 | 手动重试死信 | 成功后续投，写审计；对 `delivered` 重试返回 409 |
| TC-DLV-008 | 一事件多目标 | 生成多条投递记录，单目标故障不影响其他目标 |
| TC-DLV-009 | 凭证不泄漏 | 响应、日志、异常堆栈中均无明文密钥 |
| TC-DLV-010 | Syslog 输出 | 报文格式符合 `OPEN-005` 定稿 |
| TC-DLV-011 | 下游恢复 | 自动续投，无需人工 |
| TC-DLV-012 | 重复投递风险记录 | 超时后被下游已收但本端判失败 → 记录为已知限制（不谎称精确一次） |

### 3.7 指标与审计 `TC-MET`

| ID | 用例 | 期望 |
|---|---|---|
| TC-MET-001 | 指标数字可用 SQL 复现 | 接口值与手写 SQL 一致（容差 0） |
| TC-MET-002 | 分母为 0 | 返回 `null` + `insufficientData`，不是 0% |
| TC-MET-003 | 口径字段 | 响应含 `window` 与 `caliber` |
| TC-MET-004 | 跨租户指标 | 只统计本租户 |
| TC-MET-005 | 敏感操作必写审计 | 启停设备、发布模板、改目标、手动重试、登录 |
| TC-MET-006 | 审计不可改 | 无更新/删除接口 |

---

## 4. 端到端场景 `TC-E2E`

| ID | 步骤 | 验证点 |
|---|---|---|
| TC-E2E-001 | 创建租户 → 创建设备 → 配 Syslog → 发合法日志 | `raw_events` 有记录，状态 `normalized` |
| TC-E2E-002 | 校验标准事件字段 | `tenant_id`/`device_id`/`raw_event_id`/模板版本/时间正确，`event_data` 含原始字段 |
| TC-E2E-003 | 发非法日志 | `quarantined_events` 有记录，`error_code` 正确，`raw` 状态 `quarantined` |
| TC-E2E-004 | 配下游 HTTP → 验证投递 | `delivery_records.delivered`，模拟服务收到内容 |
| TC-E2E-005 | 停止下游 → 继续发日志 | 失败记录 + `retrying`，原始日志仍正常落库 |
| TC-E2E-006 | 恢复下游 | 自动续投成功 |
| TC-E2E-007 | 另一租户登录查询上述数据 | 全部 403/404 |
| TC-E2E-008 | 生成验收报告 | 报告数字与库内实际一致，口径可见 |

---

## 5. 故障演练剧本 `DR`

每次演练必须记录：**注入方式 / 预期行为 / 实际行为 / 恢复步骤 / 数据完整性校验结果 / 结论与遗留问题**。报告存放在 `docs/` 下（阶段 8 建立 `docs/reports/`）。

| ID | 场景 | 注入方式 | 预期 | 完整性校验 |
|---|---|---|---|---|
| DR-01 | Redis 暂时不可用 | `docker pause redis` 60s | Collector 仍能落库；入队失败计数上升；恢复后扫描补投 | `raw_events` 总数 = 发送数（UDP 扣除已记录丢弃）；`normalized` 最终收敛 |
| DR-02 | PostgreSQL 暂时不可用 | `docker pause postgres` 30s | 不 ACK；不无限内存堆积；恢复后继续 | 无重复事件，无丢失确认 |
| DR-03 | Processor 被强杀 | `kill -9` 处理中 | 消息留 Pending，重启后认领 | 事件数 = 原始数（无重复） |
| DR-04 | Dispatcher 被强杀 | `kill -9` 发送中 | 投递记录停在 `retrying`，重启后续投 | 下游收到的条数 ≤ 事件数（接受重复，不允许静默丢失） |
| DR-05 | 下游 HTTP 超时/5xx | 模拟服务开关故障 | 按退避重试，超限死信 | 死信数量可解释 |
| DR-06 | 消费者重复处理同一消息 | 手工 `XADD` 同一 `raw_event_id` 两次 | 只产生一条事件 | `UNIQUE(raw_event_id)` 生效 |
| DR-07 | 超长日志 | 发送 1MB 单条 | 截断或拒绝，行为与配置一致并计数 | 进程不 OOM |
| DR-08 | 格式错误日志 | 发送垃圾字节 / 无换行 | 进隔离，不影响后续日志 | 后续合法日志仍正常处理 |
| DR-09 | 网络连接中断 | `docker network disconnect` | 连接断开被感知，无 fd 泄漏 | 恢复后可重连 |
| DR-10 | Redis 重启后的消息恢复 | `docker restart redis` | 未 ACK 可恢复；观察并记录已 ACK 是否重放 | 事件数不重复 |

---

## 6. 性能测试方案

**报告必须包含**（缺一项即视为无效报告）：

- 硬件：CPU 核数/型号、内存、磁盘类型、网络。
- 软件：OS、Python、PostgreSQL、Redis、Docker 版本。
- 输入画像：日志平均/最大字节数、设备模拟数、协议分布（UDP/TCP/HTTP）。
- 负载：速率（条/秒）、持续时间、正常/异常/突发比例。
- 消费者配置：实例数、批量大小、并发度。
- 结果：接收吞吐、处理吞吐、投递吞吐、P50/P95/P99 延迟、积压峰值、恢复时间、错误数、数据完整性。

**测试步骤**：

1. 起全栈，造 3 台设备 + 3 个模板（正常/异常比例固定）。
2. 阶梯加压：1k → 5k → 10k 条/秒，每档 10 分钟，记录稳定态指标。
3. 突发测试：30 秒内推 3 倍峰值，观察积压峰值与恢复时间。
4. 故障注入下测试：处理中重启消费者，观察恢复时间。
5. 结束后核对 `raw_events` 与生成器计数。

**红线**：在没有任何执行记录前，不得对外宣称「支持 X 万 QPS」「零丢失」「毫秒级延迟」。

---

## 7. V1 验收清单（对齐 PRODUCT_PLAN §14.6）

| # | 项 | 状态 | 证据 |
|---|---|---|---|
| 1 | 本地 Docker Compose 能启动全部依赖 | ⬜ | compose 文件已就绪，**本机无 Docker 未验证**（见 P0_BASELINE §6） |
| 2 | 能创建用户、角色和租户 | ⬜ | — |
| 3 | 租户隔离负向测试通过 | ⬜ | `TC-TEN-001~008` |
| 4 | 能登记设备并配置 Syslog TCP/UDP | ⬜ | — |
| 5 | 能通过 HTTP Webhook 接收日志 | ⬜ | — |
| 6 | 原始日志能够追溯 | ⬜ | `TC-E2E-001` |
| 7 | JSON、KV、基础 Syslog 解析可用 | ⬜ | `TC-PAR-001~005` |
| 8 | 模板可以测试、发布和回滚 | ⬜ | `TC-PAR-011~014` |
| 9 | 标准事件保留模板版本信息 | ⬜ | `TC-E2E-002` |
| 10 | 解析失败进入隔离区 | ⬜ | `TC-E2E-003` |
| 11 | Redis Streams 消费和 ACK 正常 | ⬜ | `TC-MQ-001` |
| 12 | 未确认消息可恢复 | ⬜ | `TC-MQ-002/003`、`DR-03` |
| 13 | 重复消费不产生重复业务记录 | ⬜ | `TC-MQ-004`、`DR-06` |
| 14 | 下游失败可重试并进入死信 | ⬜ | `TC-DLV-002/006` |
| 15 | 能查看设备、处理和投递指标 | ⬜ | `TC-MET-001` |
| 16 | 有端到端测试 | ⬜ | `TC-E2E-001~008` |
| 17 | 有故障演练报告 | ⬜ | `DR-01~10` |
| 18 | 有性能测试报告 | ⬜ | §6 |
| 19 | 有部署、备份、恢复和升级文档 | ⬜ | 阶段 8 |

---

### 7.1 认证与前端会话协调专项验收（`DEC-010`）

这部分标准高于普通用例：它是"能否对外宣称支持多标签使用"的依据。

| # | 验收标准 | 验证方式 | 状态 |
|---|---|---|---|
| A1 | 旧 Refresh Token 轮转后**立即**失效（无任何宽限） | `TC-AUTH-006` `TC-AUTH-031` | ⬜ |
| A2 | 旧 Refresh Token 再次使用 → 吊销对应 `family_id` 全部 token | `TC-AUTH-007` + 查库确认整族 `revoked` | ⬜ |
| A3 | 服务端**不存在** 3–5 秒宽限窗口（代码/配置/常量均无） | 代码审查 + `TC-AUTH-031` 的静态断言 | ⬜ |
| A4 | 同标签页：统一请求层实现 Refresh Promise 单飞 | `TC-AUTH-023`（网络请求计数 = 1） | ⬜ |
| A5 | 跨标签页：Web Locks 互斥 + BroadcastChannel 结果广播生效 | `TC-AUTH-026` `TC-AUTH-027`，**Playwright（Chromium）真实浏览器、同一 context 多 page**，刷新计数 = 1 且无额外轮转 | ⬜ |
| A6 | 无 Web Locks 时有明确降级实现与告警，不静默退化 | `TC-AUTH-029` `TC-AUTH-030`，**Playwright** 在页面初始化前移除能力后验证 | ⬜ |
| A7 | Refresh Token 全程 HttpOnly，前端不读取、不传递明文 | `TC-AUTH-012` + 前端代码审查（无读取 refresh Cookie 的语句） | ⬜ |
| A8 | 并发/重放/刷新失败四类场景均有可重复的自动化用例 | `TC-AUTH-023~032` 全部 🟩 | ⬜ |
| A9 | 非 HTTPS 部署被明确标注为降级模式（交付文档与界面提示一致） | 文档核对 + 部署演练 | ⬜ |

> 未通过 A1–A8 之前，README / 交付文档中**不得**出现"支持多标签页"之类的表述。
>
> **A5/A6 的证据只能是 Playwright 在真实 Chromium 中的运行结果**（附 HTML 报告或 CI 链接）。Vitest + Mock 的绿灯、手工点两下标签页的截图，都不计入（`DEC-011`）。

---

## 8. 执行方式

> 完整安装与 CI 细节见 [ADR-002](adr/ADR-002-playwright-browser-e2e.md) §4 与 [DEPENDENCIES.md](DEPENDENCIES.md)。

### 8.1 后端（Pytest）

```bash
python -m pip install -e ".[dev]"        # 首次
python -m pytest -q                      # 单元（默认只跑 unit，不连真实依赖）
python -m pytest -q -m integration       # 集成（需 PG/Redis + SECDATA_INTEGRATION=1）
python -m pytest -q -m e2e               # 接口级端到端（需全栈，不经浏览器）
python -m pytest -q --cov=app --cov=processor --cov=collector --cov=dispatcher
```

约定：`pytest` marker 必须区分 `unit` / `integration` / `e2e`，默认只跑 `unit`；集成用例在未设 `SECDATA_INTEGRATION=1` 时**跳过而不是失败**，避免"看起来通过"。

**P0 实际执行记录（2026-12-08）**

```
$ python -m pytest -q
14 passed, 3 skipped in 0.44s
  SKIPPED  test_dependencies.py::test_database_reachable        （需真实 PostgreSQL）
  SKIPPED  test_dependencies.py::test_redis_reachable          （需真实 Redis）
  SKIPPED  test_dependencies.py::test_readyz_is_200_when_dependencies_ready
```

已覆盖：`/healthz` 200、`/healthz` 不查依赖、`/readyz` 无依赖时 503 + 逐项明细、X-Request-Id 生成与透传、`/api/v1/*` 为 404、配置默认值/环境变量覆盖/非法 `APP_ENV` 拒绝/CORS 拆分/同步 URL 转换、Settings 单例、命名规范完整、**P0 不得注册业务表**。

未执行：3 条集成用例（本机无 PostgreSQL/Redis）。

### 8.2 前端（Playwright，Chromium）

```bash
# 首次：安装依赖与浏览器（约 150MB）
cd frontend && npm install && npx playwright install chromium

# Linux / CI 缺系统库时
npx playwright install --with-deps chromium

# 运行
npx playwright test                          # 全部 E2E
npx playwright test -g "TC-AUTH-02[6-9]"     # 只跑跨标签/降级用例
npx playwright test --headed                 # 观察并发时序
npx playwright show-report                   # HTML 报告（A5/A6 的证据）
```

要求：

- **V1 只要求 Chromium 项目全绿**；WebKit / Firefox 可预置 project 但不纳入 V1 验收。
- 跨标签用例**必须同一 `browserContext` 开多 `page`**（ADR-002 §2.1），否则假通过。
- 失败时保留 trace / screenshot（`trace: 'on-first-retry'`），并发时序问题只能靠它复盘。
- E2E 依赖后端已启动（`docker compose up -d`），前端 dev server 由 `webServer` 配置托管（P1-21 落地）。

### 8.3 CI

- 三个 job 分开：`backend-test`（Pytest）、`frontend-unit`（Vitest）、`frontend-e2e`（Playwright + Chromium）。
- 浏览器按 `package-lock.json` 中 Playwright 版本做 cache key，避免每次重下。
- 失败上传 `playwright-report/` 与 `test-results/` 为 artifact。
- **任一 job 失败不得被其它绿灯掩盖**；E2E 失败不可用"重跑一次就过"结案，必须定位并发时序原因。

### 8.4 尚未覆盖（诚实标注）

- Safari / Firefox 的并发与降级行为**未验证**（V1 只跑 Chromium）。
- Playwright 默认以 `localhost` 运行（secure context），因此**测不到"HTTP 部署下 Web Locks 缺失"的真实场景**——该场景靠 §8.2 的能力注入用例覆盖，并需在部署演练中人工确认一次。
- 包管理器暂按 `npm`；P0 若改 `pnpm`/`yarn`，本文件与 ADR-002 的命令同步更新。

---

## 变更记录

| 日期 | 版本 | 变更 |
|---|---|---|
| 2026-12-08 | V1.4 | P0 执行：§8.1 换成实测命令与结果（14 passed / 3 skipped），补"跳过而非失败"的约定；集成用例仍 0 条执行 |
| 2026-12-08 | V1.3 | 确认 Playwright 为正式依赖（`DEC-011` / `ADR-002`）：§1 分层表拆出「前端 E2E（真实浏览器）」并标明运行器分工（Pytest / Vitest / Playwright 三者边界）；§2 补"同一 context 多 page"与失败证据要求；A5/A6 明确证据只能是 Playwright Chromium 结果；§8 重写为 8.1 后端 / 8.2 前端 / 8.3 CI / 8.4 未覆盖项，删除原"待确认依赖"注记 |
| 2026-12-08 | V1.2 | 新增 `TC-AUTH-023~032`（同标签单飞、跨标签互斥与复用、登出同步、Web Locks 缺失降级、无宽限窗口、刷新中断）与 §7.1 认证专项验收 A1–A9；总用例 90 → 100 条，仍 0 条执行 |
| 2026-12-08 | V1.1 | `TC-AUTH` 从 10 条扩到 22 条，覆盖 refresh 轮转、重放吊销、全量撤销、Cookie 属性、CSRF、Last Admin 保护、跨租户多角色；总用例 78 → 90 条。此时仍 0 条执行 |
| 2026-12-08 | V1.0 | 首次建立：5 层测试策略、7 组共 78 条用例、10 个故障演练剧本、性能报告字段、19 项验收清单（全部 ⬜） |
