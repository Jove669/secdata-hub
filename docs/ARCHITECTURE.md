# SecData Hub 技术架构设计

> 文档版本：V1.19
> 文档状态：部分实现
> 最后更新：2026-12-16
> 上级索引：[INDEX.md](INDEX.md)　｜　需求来源：[PRODUCT_PLAN.md](PRODUCT_PLAN.md) 第 5、7、8 章

本文件回答「系统怎么组成、数据怎么流动、失败怎么恢复」。产品为什么这么设计看 `PRODUCT_PLAN.md`；表字段看 `DATA_MODEL.md`；接口看 `API_SPEC.md`。

---

## 1. 设计目标与约束

| 目标 | 含义 | 反目标（明确不做） |
|---|---|---|
| 端到端正确性优先 | 每条日志能追溯来源、处理过程、投递结果 | 不在没有基准数据前优化吞吐 |
| 可靠性可验证 | 崩溃、重启、重复投递后可恢复且可证明 | 不承诺"零丢失"（UDP 物理上做不到） |
| 租户硬隔离 | 越权在数据库约束 + 后端授权两层被阻断 | 不靠前端隐藏菜单实现权限 |
| 可私有化交付 | 一套 compose 起完整环境 | 不依赖公有云托管服务 |
| 实现可解释 | 每个机制都能讲清取舍与限制 | 不为"看起来高级"引入中间件 |

**部署形态**：单机 Docker Compose 起步，允许横向增加 consumer 实例数，但不做集群调度、不做多活。

---

## 2. 进程拓扑

四个代码目录 = 四个独立进程 + 一个前端静态站点。它们只通过 PostgreSQL 和 Redis 耦合，**进程之间没有 HTTP/gRPC 调用**。这是关键约束：任何"Collector 调用 Processor 接口"的设计都是错的。

```mermaid
flowchart TD
    SRC["安全设备 / 日志源<br/>Syslog UDP/TCP · HTTP"] --> COL

    subgraph DP["数据面"]
        COL["collector 进程<br/>接收 · 限流 · 来源识别"]
        RAW[("PostgreSQL<br/>raw_events + raw_event_payloads")]
        Q[("Redis Streams<br/>事件队列")]
        PROC["processor 进程<br/>解析 · 映射 · 校验"]
        QAR[("quarantined_events")]
        NE[("normalized_events")]
        DISP["dispatcher 进程<br/>路由 · 重试 · 死信"]
        DLR[("delivery_records + delivery_attempts")]
    end

    COL -->|1 先持久化| RAW
    RAW -->|2 后入队| Q
    Q -->|3 消费| PROC
    PROC -->|失败| QAR
    PROC -->|成功| NE
    NE -->|待投递| DISP
    DISP -->|领取与回写| DLR
    DLR -->|到期或租约过期| DISP
    DISP --> DST["客户 SIEM / SOC"]

    subgraph MP["管理面"]
        FE["Vue 3 前端"] --> API["backend 进程<br/>FastAPI /api/v1"]
        API --> RAW
        API --> NE
        API --> DLR
    end

    Q -.->|只读状态| API
```

### 2.1 进程职责与边界

| 进程 | 目录 | 入口 | 负责 | 明确不负责 |
|---|---|---|---|---|
| backend | `backend/` | Uvicorn + FastAPI | 认证、租户、设备、模板、事件查询、投递重试、指标、审计、报告 | 不接收生产日志，不写 Streams。仅按 §7.2 试解析样例 |
| collector | `collector/` | asyncio 独立进程 | Syslog UDP/TCP、HTTP 监听；framing；来源识别；长度与速率限制；原始日志落库；入队 | 不解析业务字段、不做字段映射 |
| processor | `processor/` | asyncio 独立进程 | 消费与补偿扫描、租约回收、模板加载、解析校验、提交标准事件 / 隔离 / 处理死信、ACK | 不改模板配置、不发下游 |
| dispatcher | `dispatcher/` | asyncio 独立进程 | 取待投递事件；按目标路由；HTTP / Syslog 发送；重试与退避；死信；写投递记录 | 不重新解析、不改事件内容 |
| frontend | `frontend/` | 静态文件 + Nginx | 全部管理界面 | 不做权限终判、不直连数据库 |

**工程化形态（`DEC-012`）**：四个 Python 进程由**同一个分发包**提供（一次 `pip install -e .`），用四条命令启动：

| 进程 | 启动命令 |
|---|---|
| backend | `uvicorn app.main:app --host 0.0.0.0 --port 8000`（工作目录 `backend/`） |
| collector | `python -m collector` |
| processor | `python -m processor` |
| dispatcher | `python -m dispatcher` |

`app/core/`（config、logging、db、redis）是**四个进程共享的基础设施层**，不是 backend 专属：数据面进程也用它读配置、配日志、拿连接。
但 `app/api`、`app/services`、`app/repositories` 只属于 backend——**数据面不得 import 它们**，否则进程边界名存实亡。

### 2.2 为什么不拆微服务

单个私有化客户的数据量在单机 PostgreSQL + Redis 能覆盖的范围内；拆分的唯一收益是可独立扩容，而代价是分布式事务、服务发现、部署复杂度、故障面增大。V1 的目标是**链路正确**，不是分布式架构展示。若将来吞吐成为真实瓶颈，演进顺序见第 12 章。

---

## 3. 管理面设计

模块化单体：一个 FastAPI 应用，内部按领域分模块，模块之间通过 service 层调用，不通过 HTTP 互调。

| 模块 | 职责 | 主要依赖表 |
|---|---|---|
| Auth | 登录、受限改密、Token 签发与刷新、认证版本校验、当前用户 | `users` `refresh_tokens` |
| IAM | 用户、角色、权限、成员关系 | `users` `roles` `permissions` `user_roles` `role_permissions` `tenant_members` |
| Tenant | 租户生命周期（创建、停用、软删） | `tenants` |
| Device | 设备登记、状态、启用停用、健康视图 | `devices` `device_endpoints` |
| Ingestion | 端点分配、来源白名单、协议参数与接入开关（DEC-024） | `devices` `ingestion_configs` `device_endpoints` |
| ParserTemplate | 模板 CRUD、版本、测试、发布、回滚、设备绑定 | `parser_templates` `parser_template_versions` `device_parser_bindings` |
| Destination | 下游目标与凭证（加密存储） | `output_destinations` |
| 事件查询 | 原始日志、标准事件和隔离列表的授权查询、游标与安全展示 | `raw_events` `raw_event_payloads` `normalized_events` `quarantined_events` |
| Delivery | 投递记录游标查询、尝试明细翻页、手动重试 | `delivery_records` |
| Metrics | 质量指标聚合与查询 | 聚合查询 `raw_events` `normalized_events` `delivery_records` |
| Audit | 敏感操作审计写入与查询 | `audit_logs` |
| Report | 接入验收报告生成与导出 | 聚合 + `report_jobs`（可选） |

**分层约定**（`backend/app/`）：`api`（路由 + 参数校验）→ `services`（业务编排 + 事务边界）→ `repositories`（数据访问）→ `models`（ORM）。路由里不写 SQL，repository 里不写业务判断，service 不直接依赖 Request 对象。

**租户作用域**　管理面先认证，再按 [ADR-003](adr/ADR-003-tenant-authorization-context.md) 构造请求级授权上下文，包含调用者、经核验的范围、目标和生效权限。租户业务 repository 必须接收已验证范围，查询、关联、聚合和写入均受其约束。禁止以空值表示全量。

### 事件列表分页

**DEC-026 · 设计已定，P3 至 P6 待实现。** 配置列表保留页码。四类高频写入列表按[接口契约](API_SPEC.md#事件游标契约)使用 Keyset 分页。路由层验证输入，服务层每页重新授权并核对游标，数据访问层应用已验证范围和[复合排序边界](DATA_MODEL.md#事件查询索引)。

1. **选行。** 固定时间窗口与筛选条件，在授权范围内按时间、表内 ID 同向降序，续页严格小于上一页最后一对值。保留 PostgreSQL 微秒精度，ID 使用 UUID 原生顺序。无需查询边界行，因此边界行被删后仍能继续。
2. **确定下一页。** 查找最多 `pageSize + 1` 条符合所有条件且可见的主记录。额外一条只用于判断 `hasMore`。先按主记录分页再加载一对多明细，涉及汇总状态的过滤必须在分页前完成。只拼装当前页允许输出的字段。
3. **安全搜索。** 关键词只匹配当次允许展示的预览或安全摘要。若不能在 SQL 中等价过滤，按相同排序分批读已授权候选，在本页同一 PostgreSQL 快照（多语句读取使用 REPEATABLE READ）、同一到期判定时刻内过滤，直到找到足够的匹配或确实读完。内部扫描位置与客户端边界分开。超时按 API_SPEC §1.4 失败，不能把候选不足或扫描中断当成末页。
4. **并发。** 每次请求独立读取，页间不保持数据库事务。固定窗口和严格边界能避免列表头部插入引起的偏移。迟到数据落在边界之后时可能出现在后页，已越过的部分需刷新。状态变化、撤权、到期和删除即时影响后续请求。返回上一页时数据可能已有变化。

#### 游标签发与校验

服务端生成短期游标。载荷只含格式版本、末行排序时间（UTC 微秒整数）、该行 UUID 和过期时间。自签发起 15 分钟有效，到期即失效。`before` 使用无填充 Base64URL 载荷和签名，以点分隔，客户端视为不可拆解的字符串。编码不提供保密性。

- 用独立的服务端密钥做 HMAC-SHA-256。将载荷和上下文组成固定顺序的 JSON 数组，使用 UTF-8 紧凑编码签名。上下文包括用户 ID、路由、已验证的租户范围、实际时间窗口、有效页大小和排序后的全部筛选键值。按参数类型规范化 UUID、时间和整数，关键词保留实际匹配文本。上下文只参与验签，不放入游标。
- 先限制长度和结构，逐页重新授权，再以本次查询重建上下文并恒定时间比较签名。验签后校验版本、过期时间和边界。只将已核验的边界作为绑定参数。密钥使用独立的高熵随机值，由服务端安全管理，实例间一致，不与认证或下游密钥混用。轮换后旧游标失效，缺密钥禁止降级。此处不新增实际配置。

---

## 4. 数据面详细设计

### 4.1 Collector

内部结构：

```mermaid
flowchart LR
    U["UDP 数据报"] --> R["按协议和本地接收端口查端点"]
    T["TCP 连接"] --> R
    H["HTTP Webhook"] --> V["按路径凭证摘要查端点"]
    R --> G{"来源与开关允许？"}
    V --> G
    G -->|否或无法确认| X["拒收并计数"]
    G -->|是| N["按端点分帧与校验长度<br/>限流和有界队列"]
    N --> L{"T1 复核仍通过？"}
    L -->|否| X
    L -->|是| W["同事务提交元数据与正文"]
    W --> E["入队 Streams"]
```

#### 4.1.1 TCP framing（最高风险点）

TCP 是字节流，**不存在消息边界**，一次 `read()` 可能拿到半条、多条或一条半日志。必须显式实现 framing：

| 模式 | 规则 | 适用 |
|---|---|---|
| `newline`（默认） | 以 `\n` 为分隔符；保留跨 chunk 的残留缓冲区 | 绝大多数 Syslog TCP 设备 |
| `octet-counting` | 以 `MSG-LEN SP MSG` 前缀定长读取 | RFC 6587 严格实现的部分设备 |

实现要点（阶段 3 必做）：

- 每个连接维护独立的残留缓冲，连接关闭时残留内容按"不完整消息"处理并记录（不静默丢弃，可配置为提交或丢弃并计数）。
- 单条消息最大长度可配置（默认建议 64 KiB），超长时截断并计数或直接判为超长丢弃，二者必须显式选择并写入 `ARCHITECTURE` 与配置说明。
- 连接空闲超时、单连接最大持续时长、最大并发连接数必须有上限。
- 背压：单连接读缓冲有上限，读满未消费时暂停 `await reader.read()`，不允许无限堆积。

#### 4.1.2 UDP

- 单数据报最大长度限制（默认建议 8 KiB，超过即计数丢弃并记日志）。
- UDP 天然不保证送达 / 顺序 / 去重，**接口和文档中都不得承诺不丢**。
- 高流量时的丢弃量必须暴露为指标（`collector_udp_dropped_total`）。

#### 4.1.3 HTTP Webhook

- 请求体大小上限、Content-Type 校验、单租户/单设备限流。
- 生产入口强制 HTTPS。Collector 计算路径凭证的 SHA-256 摘要，按 `device_endpoints.path_token_hash` 唯一匹配。替换提交后旧值失效，任何日志、指标或错误均不得包含完整 URL、原始路径和摘要。
- 设备必须已登记且启用。无法通过来源和状态检查时按 §4.1.4 拒收并计数，所需配置读取失败返回 503。
- 返回语义：`202 Accepted` 只代表**已持久化**，不代表已解析、已投递。这个语义差异必须在 `API_SPEC.md` 写清。

#### 4.1.4 入站端点归属

**DEC-024 · P2 登记，P3 接收，均未实现。** 端点是一条把接收入口关联到设备与租户的配置。[设备登记](API_SPEC.md#41-接入端点管理)与[数据库约束](DATA_MODEL.md#端点约束)共同保证入口唯一。

| 入口 | 如何找到端点 | 如何取得来源地址 |
|---|---|---|
| Syslog TCP / UDP | 协议与 Collector 实际接收端口精确匹配一条记录。TCP 按该端点选择分帧方式 | 连接对端或数据报来源。忽略发送方临时端口、管理 IP、报文头和正文中的身份声明 |
| HTTP Webhook | 共享入口，按路径凭证摘要唯一匹配 HTTP 端点 | 受控开发直连取对端。生产只允许指定可信代理清除客户端自报值后写入单一真实来源地址。代理链不可信、地址缺失或歧义时拒收 |

1. 只接受未删除且状态为 `active` 的租户、未删除且 `enabled` 的设备、`active` 端点和已打开的 `ingestion_configs.enabled`。逐项核对所属关系，来源地址须命中设备白名单。仅明确的本地开发环境可按[设备模型 §5.1](DATA_MODEL.md)使用 NULL 例外。接收入口未就绪不得换用其他端口。
2. TCP 建连先查端点，每帧重新检查。UDP 每报、HTTP 每请求独立检查。排队中的数据保留最初的端点、设备、租户、协议与来源，HTTP 还需能在内存中复核本次摘要。不能在等待期间重新匹配到其他设备。
3. 写入事务 T1 在主库按租户、设备、端点、接入配置的顺序加共享行锁（`FOR SHARE`），同类按 ID 排序。管理写入按相同顺序锁定涉及的行。复核原绑定、来源、开关及 HTTP 摘要，持锁到提交，不在锁内等网络输入。变更先提交则按新配置裁决，T1 先提交则保留已接收记录。撤销不改写历史。提交结果不明仍按 §4.2 查证。
4. 匹配不到、核验不通过或读取配置失败时，UDP 丢弃，TCP 关闭并舍弃未通过的缓冲，HTTP 按 [§9.1](API_SPEC.md#91-post-ingestpathtoken) 拒绝。收到的拒绝输入按协议与固定原因累计 `collector_receive_errors_total`，UDP 同时计入丢弃量。不保存正文、不建隔离记录、不送 Redis、不指定默认租户。`unmatched` 仅为安全日志中的路由占位值。

**共享出口的限制。** 例如两台设备都显示为 `203.0.113.10`，分别发往 TCP 1514 与 1515 时，可按目标端口区分。若双方能互投，白名单仍可能同时命中。端口只用于路由，IP 也无法证明设备身份，UDP 还存在伪造风险。须在共享出口前限制每台设备可达的目标，或经受控转发隔离。无法保证时不启用该 Syslog 接入，改用每台设备独立凭证的 HTTPS Webhook。

### 4.2 原始日志写入与入队（一致性核心）

**DEC-020 · 设计已确认，未实现。** PostgreSQL 保存业务事实，Redis Streams 传递处理通知。[DEC-025](#原始日志批量写入) 确定一次提交的范围。对每条已提交的记录执行下列流程。

```mermaid
sequenceDiagram
    participant C as Collector
    participant P as PostgreSQL
    participant R as Redis
    participant S as 补偿扫描
    participant X as Processor

    C->>P: T1 按批复核并写元数据、正文与首次补偿时间
    P-->>C: 确认整批提交，以下按原始记录分别处理
    C->>R: XADD raw_event_id
    alt 入队成功
        R-->>C: Stream 消息 ID
        C->>P: 记录成功入队时间
    else 失败或结果未知
        Note over C,P: 已提交的记录保留，按期补偿
    end
    opt 仍待处理且已到补偿时间
        S->>P: 短事务预留下一个扫描时间并提交
        S->>R: XADD 同一个 raw_event_id
    end
    X->>R: 读取新消息或认领 Pending
    X->>P: T2 领取租约并提交
    Note over X: 在事务外解析
    X->>P: T3 复核资格并原子写入结果和状态
    opt 已确认终态与结果一致
        X->>R: XACK 对应消息 ID
    end
```

**必须满足的性质**

1. 消息里的 `raw_event_id` 是唯一业务关联键；不依赖 Redis 消息 ID 做业务判断（Stream 可能被裁剪）。
2. 重复入队是允许的（正常入队 + 补偿扫描可能撞车），**幂等由消费端保证**，不靠"保证只入队一次"。
3. 首次入队与补投均在数据库提交后执行。成功回写只更新 `enqueued_at`，按已确认的入队时间单调更新，迟到回写不得重置状态、代次或调度。未回写也能补偿。
4. Redis 不可用时 Collector 仍提交原始日志，记录安全错误和计数。仅在达到明确的积压阈值后按 §6.5 背压。HTTP 202 要求已确认持久化。T1 提交结果未知时先按原 ID 查证元数据与正文均已写入且归属一致，未确认前不返回 202、不入队，不以新 ID 盲写。

#### 原始日志批量写入

**DEC-025 · 设计已确认，P3 待实现。** 一批对应一次 PostgreSQL 事务 T1。只在内存中短暂收集，不另写本地缓存文件。等待凑批时不持有数据库连接或行锁。

| 入口 | 一批的范围 | 何时交给写入任务 |
|---|---|---|
| Syslog TCP / UDP | 按租户、设备、端点分开，同一端点串行。每条保留实际来源、原始 ID、接收时间和长度 | 默认满 100 条，或首条入队满 100 毫秒，先到者触发。条数可由 [batchSize](API_SPEC.md#批量参数) 调低 |
| HTTP Webhook | 一个请求一批。单条 JSON 或逐行 NDJSON，不和其他请求合并 | 整体验证通过即提交写入任务，不等 Syslog 计时器。按 [§9.1](API_SPEC.md#91-post-ingestpathtoken) 整批确认 |

- **计时和容量。** 使用单调时钟，从第一条开始计时，后续到达不能重置。到期立即安排写入，即使没有下一条。数量与时间同时触发只能取走一次。100 毫秒仅限制主动等待，排队、锁等待和提交另计。内存紧张或正常停机可提前封批。批量参数在首条入队时固定，后续修改从下一批生效。端点无待处理记录时释放定时器和缓冲。
- **验证与提交。** 入队前检查传输格式、长度及正文能否无损写入 PostgreSQL text，业务字段交给 Processor。每条先分配稳定的 `raw_event_id`。T1 按 [DEC-024](#414-入站端点归属) 锁内逐条复核。Syslog 仅剔除已失去授权的输入并计数，全部拒收时不写入。HTTP 任一条不合格则整请求拒收。通过复核的所有元数据、正文与首次调度信息一起提交，任何数据库写入失败整笔回滚。
- **结果不明。** 放弃原连接，用新连接向主库按原 ID 集合逐一核对归属、元数据和对应正文。确认整批齐全后才允许报告成功并逐条通知。查无记录不能直接推断回滚。部分可见、归属不符或到期仍不能确认时告警并转受控核验，不盲重写、不主动入队、不发 202。已提交行仍受 §6.2 补偿保护。
- **提交后。** 每条记录独立 `XADD`。中途失败不重写整批，未通知的记录按各自的补偿时间恢复。HTTP 响应丢失后，发送方重发可能产生新的原始记录，消费端幂等只覆盖同一个原始 ID。

### 4.3 Processor

```mermaid
flowchart LR
    A["新消息或 Pending 认领"] --> B{"核验原始记录与归属"}
    B -->|终态且结果一致| ACK["XACK 当前消息"]
    B -->|缺失或矛盾| STOP["告警，保留待核验"]
    B -->|未到期或已有有效租约| WAIT["暂不处理，保留 Pending"]
    B -->|可领取| C["T2 短事务领取"]
    C -->|领取成功| D["按绑定版本解析、映射和校验"]
    C -->|竞争失败| WAIT
    D --> E{"T3 锁行复核"}
    E -->|失去资格| WAIT
    E -->|结果与终态已提交| ACK
    E -->|可恢复错误，已登记退避| WAIT
    E -->|提交结果未知| CHECK["新连接查证"]
    CHECK --> B
```

要点：

- 首次成功领取时按[设备模板绑定](#设备模板绑定)固定本轮解析版本。提交后加载该版规则，自动重试和租约回收不重新选版。
- 内存只按 `(template_id, version)` 有界缓存已发布的不可变规则。先核验绑定与归属，未命中按原键加载。禁止缓存设备当前指向来决定首次领取，禁止找不到时改用最新版。
- 从 PostgreSQL 读取并核验租户、设备及端点关联。按[处理事务与确认](#处理事务与确认)区分可恢复故障、隔离、处理死信和异常记录。Redis 认领不授予数据库写入资格。

### 4.4 Dispatcher

**DEC-022 · 设计已确认，未实现。** [两分钟示例](learning-notes/002-redis-streams-reliability.md#同一条事件发往三个目标) · [数据约束](DATA_MODEL.md#投递一致性约束) · [验收矩阵](TEST_PLAN.md#多目标投递验收)

- Dispatcher 首次路由时确定目标。一个标准事件对应零到多个目标，每个目标一条投递记录，每次领取一条尝试明细。API 只提交重试请求，发送统一由 Dispatcher 执行。
- 先处理尚未路由的事件，再从投递记录中找已到期的工作。两类扫描独立推进，按目标限制并发与速率。某个目标持续失败时其他目标仍须取得执行机会。
- 状态汇总见 §5.2。路由、发送与故障恢复见[投递事务](#投递事务)。不改变 Processor 的 T3 或 Redis ACK 条件。
- 下游凭证解密只在使用瞬间进行，不落日志、不进异常堆栈。
- 携带凭证的 HTTP 下游在生产必须使用 HTTPS。配置中的普通 URL 与请求头禁止夹带密钥。异常和下游响应仅留安全分类、耗时与脱敏摘要，过滤失败时省略摘要。

#### Syslog 输出契约

**DEC-023 · 已确认，待 P6 实现。** `syslog_tcp` 与 `syslog_udp` 都使用 [RFC 5424 §6](https://www.rfc-editor.org/rfc/rfc5424#section-6) 报文，`MSG` 内放标准事件的 JSON 子集。仅针对 Dispatcher 出站，不改变 §4.1.1 的接入分帧、§7 的库内字段或 HTTP 输出。配置见[目标接口](API_SPEC.md#syslog-目标配置)，完整样例见[逐字节对照](../sample-data/README.md#syslog-报文样例)。

**从标准事件取值。** 按 §6.7 复核同一租户的原始元数据、标准事件、投递记录与目标。只从本次投递关联的已保存标准事件构造新对象。以下按输出顺序列出全部允许字段，缺失可选项时省略键，禁止用原文、预览、当前模板或任意嵌套对象补齐。

| JSON 字段 | 来源和校验 |
|---|---|
| `event_id`、`device_id`、`schema_version` | 必填。标准事件 ID 与设备 ID 用小写连字符 UUID，版本仅 `v1`。重试沿用同一事件 ID |
| `event_category` | 必填，使用 DATA_MODEL §7.2 的六个类别 |
| `event_type`、`event_action` | 可选。V1 出站仅原样保留类型 `firewall`、`waf`、`ssh_login` 和动作 `allow`、`deny`、`login`、`允许`、`拒绝`。逐项精确匹配，其他值省略，不从自由文本提取 |
| `source`、`destination` | 可选。仅含按顺序排列的 `ip` 和 `port`。取对应的标准源或目的地址与端口列，地址为不含掩码的单个 IPv4 或 IPv6 主机地址，端口为 0 至 65535 的整数。缺值省略，空对象省略，非法值拒发 |
| `@timestamp`、`received_at` | 必填，分别取 `event_time` 与 `received_at`。统一 UTC，固定六位小数和 `Z`。重试不得改为发送时间 |
| `event_data` | 必填。只构造 `_time_source`，值来自受控列 `event_time_source`，限定 `parsed`、`device_reported`、`fallback_received_at`。兜底时 `@timestamp` 与 `received_at` 相等且必须带来源。禁止读取同名的原始输入键 |

`tenant_id` 仅用于授权与归属核对。禁止发送原始正文、自由文本 `message`、主机名、未映射字段、任意凭证、投递错误和内部配置。此清单只限制出站内容，不删库内字段。归属或关联异常按 §6.7 停止并告警，不能作为普通编码错误跳过。

**编码与边界。** 先生成无多余空格、无换行的紧凑 JSON。按 JSON 规则转义引号、反斜杠和控制字符，其他中文直接编码为 UTF-8。使用最短合法编码，拒绝无效 Unicode。禁止拼接输入形成报文头。

1. 报文头与结构化数据为 `<134>1 TIMESTAMP - secdata-hub - event -`，后接一个 ASCII 空格。`134` 表示 local0 与 informational，只标识转发服务，不能用它推断源事件严重性。`TIMESTAMP` 取输出的 `@timestamp`。HOSTNAME、PROCID、STRUCTURED-DATA 均为 `-`，MSGID 固定 `event`。
2. `MSG` 采用 RFC 5424 的 MSG-UTF8。先写一次 `EF BB BF`，再写 JSON 的 UTF-8 字节。BOM 属于 Syslog 的编码标记，接收方在解析 JSON 前移除。末尾不加换行、NUL 或额外空格。
3. 令 N 为从 `<` 到 JSON 末尾 `}` 的总字节数，含分隔空格、BOM 和所有转义后的字节。TCP 按 [RFC 6587 §3.4.1](https://www.rfc-editor.org/rfc/rfc6587#section-3.4.1) 发送无前导零的十进制 ASCII 长度、一个空格和 N 字节。前缀不计入 N。同一连接上整帧顺序写入，不能交叉。UDP 按 [RFC 5426](https://www.rfc-editor.org/rfc/rfc5426) 每个数据报放一条完整报文，不加长度前缀，不在应用层分片。
4. 本项目对 N 的默认上限兼硬上限为 TCP 65536、UDP 1200 字节，允许按目标调低。它们不代表网络或接收端保证支持的长度。按接收端容量与路径 MTU 核对 UDP 上限，无法确认时优先采用已验证的 TCP 目标。不得自动切换传输协议。

**发送和失败。** 先按 §6.7 领取，再在网络写入前完整编码并检查长度。N 等于上限可发，超过则不发送、不截断。编码或长度失败按 [DATA_MODEL §11](DATA_MODEL.md#syslog-错误分类) 结束当前明细并立即进投递死信。目标调整后依版本规则人工重试。TCP 必须写完完整帧并通过本地流控等待，UDP 必须完成整条数据报的本地提交。部分写入、超时或断连时弃用该 TCP 连接，按剩余预算在新连接重发完整帧，不续写尾部。超时或结果无法证明时可能重复。

本地发送成功按 DEC-022 记 `delivered`，不代表对端已解析、入库或去重。Syslog 没有 HTTP 幂等请求头，接收方可按其授权来源与 `event_id` 识别重复。明文 TCP 和 UDP 均无传输加密或对端身份保证，仅在已授权的受控链路上使用。见 [ADR-004](adr/ADR-004-sensitive-data-boundary.md#syslog-数据边界)。

---

## 5. 状态机

### 5.1 原始日志处理状态（`raw_events.status`）

```mermaid
stateDiagram-v2
    [*] --> raw_persisted: T1 提交
    raw_persisted --> processing: T2 到期且领取成功
    processing --> normalized: T3 标准事件提交
    processing --> quarantined: T3 隔离提交
    processing --> raw_persisted: 瞬时错误或租约到期且仍可重试
    processing --> dead_letter: 重试耗尽或配置错误
    normalized --> [*]
    quarantined --> [*]
    dead_letter --> [*]
```

| 状态 | 业务含义 | 是否终态 |
|---|---|---|
| `raw_persisted` | 已持久化，等待首次处理或退避到期 | 否 |
| `processing` | 已领取。到期后须按 §6.2 回收，旧处理者不能再提交 | 否 |
| `normalized` | 有唯一匹配的标准事件，无隔离记录 | 是 |
| `quarantined` | 有唯一匹配的隔离记录，无标准事件 | 是 |
| `dead_letter` | 处理停止，有安全错误码和失败时间，无标准事件及隔离记录 | 是 |

`received` 仅描述提交前的内存阶段。上图覆盖自动处理，受控人工恢复见 §6.2。处理死信与 §5.2 的投递死信分别属于原始日志和投递记录，处理死信不进入解析成功率和隔离率的分母。

### 5.2 投递状态（`delivery_records.status`）

每个目标独立流转。领取期间保留 `pending` 或 `retrying`，由租约和未结束的明细表示在途。图中失败指本次领取的结果，发送前发现配置不可用也可直接停止。

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> delivered: 首次成功
    pending --> retrying: 可恢复且有剩余次数
    pending --> dead_letter: 不可恢复或次数耗尽
    retrying --> delivered: 重试成功
    retrying --> retrying: 退避或授权提前调度
    retrying --> dead_letter: 不可恢复或次数耗尽
    dead_letter --> retrying: 授权后开启新一轮
    delivered --> [*]
```

#### 多目标状态汇总

每次路由、状态变更或人工重试都在同一事务锁定标准事件，按下表从上到下取首个匹配项，更新 `normalized_events.delivery_status`。同时返回各状态的目标数。调度、清理和重试必须查明细，不能只看汇总。

| 条件 | 汇总值 | 示例或含义 |
|---|---|---|
| 还未路由 | `pending` | 目标数未知 |
| 已路由，确认目标数为零 | `not_required` | 无需投递，不计成功 |
| 任一目标正在重试或等待重试 | `retrying` | A 成功、B 重试、C 死信时，三类各 1，C 仍须单独提示 |
| 否则任一目标待投递 | `pending` | 仍有首次尝试未完成 |
| 否则存在死信 | `dead_letter` | 自动调度结束，仍有目标需处置 |
| 全部目标均成功且至少一个 | `delivered` | 全部投递完成 |

已路由的预期目标数与实际投递记录数不符、未路由却已有投递记录或关联错误时，暂停该事件的调度与清理并告警。禁止从缺行推断无需投递。

**三条不允许混淆的语义**（这是产品计划书反复强调的点）：

1. 「收到」≠「持久化」≠「入队成功」≠「下游确认」。四个成功必须分开。
2. 「设备在线状态」与「数据处理状态」与「投递状态」是三套状态，页面和接口中都不得合并成一个 `status` 字段。
3. 状态变更必须留时间戳（`received_at` / `processed_at` / `delivery_attempts.started_at`），否则无法算延迟指标。

### 5.3 账户状态与改密要求（DEC-016）

```mermaid
stateDiagram-v2
    [*] --> active
    active --> locked : 连续五次密码错误
    locked --> active : 授权解锁
    active --> disabled : 禁用
    locked --> disabled : 禁用
    disabled --> active : 授权启用
```

- `must_change_password` 独立于账户状态。创建、重置后为真。只有 active 用户本人验证旧密码并设置不同的新密码后才能清除。重置不能解除锁定，解锁不能启用禁用账户。
- 登录密码错误累计至 5 次时锁定，成功登录清零。状态变更、失败计数、版本和撤销原因见 [数据模型 §3.5](DATA_MODEL.md)。解锁必须记录原因。最后管理员也受锁定策略约束，恢复流程见 [ADR-005](adr/ADR-005-account-lifecycle-and-audit.md)。
- 租户成员移除只结束本次成员关系。后续请求仅查询未移除的成员行，重新加入分配新 ID 和明确角色，不恢复历史授权。

---

## 6. 可靠性设计

### 6.1 一致性边界

| 环节 | 保证级别 | 说明 |
|---|---|---|
| 设备 → Collector（UDP） | 尽力而为 | 物理上无法保证，文档与 UI 都不得承诺 |
| 设备 → Collector（TCP） | 连接内有序 | 断连可能丢尾部未读数据 |
| Collector → PostgreSQL | T1 提交确认后持久化 | 尚在内存或未提交的输入不在此保证内，见 [DEC-025](#原始日志批量写入) |
| PostgreSQL → Redis | 最终一致 | 靠补偿扫描收敛，窗口内消息会延迟 |
| Redis → Processor | 至少一次 | 重复消费是常态，靠幂等消化 |
| Processor → PostgreSQL | 每条原始记录只提交一个一致的处理结果 | 原始行锁、领取代次、同事务终态及结果唯一约束共同保证 |
| Dispatcher → 下游 | 以投递记录执行至少一次尝试与有限恢复，可能重复 | HTTP 以 2xx 为准。Syslog 只确认本地发送，UDP 可能丢包。均不保证下游恰好处理一次 |

### 6.2 补偿扫描与并发领取

#### 调度与业务领取

**补偿扫描只负责再次通知，T2 才授予处理权。** Processor 内的扫描任务负责补投和租约回收。持久化调度与租约的截止时间使用 PostgreSQL 的 UTC 时间，拿到行锁后读取实际当前时间，避免把等锁前的事务开始时间当成当前时间。

1. **T1 持久化。** Collector 按 §4.1.4 复核通过后写入 `raw_persisted`，首次允许立即处理，首次补偿时间设在正常入队窗口之后。同一事务保存两项时间、元数据与唯一正文。提交确认后再首次 `XADD`，载荷只含 `raw_event_id`。
2. **补投。** 仅扫描 `raw_persisted` 且 `next_enqueue_at`、`next_attempt_at` 均已到期的记录。按补偿时间和 ID 排序，有限批次 `FOR UPDATE SKIP LOCKED`，锁内复核并把下一次补偿推到未来，提交后逐条 `XADD`。首投未成功、回写失败或消息被裁剪都能重新入选。`enqueued_at` 可为空，仅作观测。预留后崩溃最多错过本次机会，后续扫描仍可补投。限制每批数量和补投速率，监测最老到期记录，避免积压下频繁补投。
3. **T2 领取。** 对新读和 `XAUTOCLAIM` 取回的消息使用同一入口。锁内核验记录、归属、状态、待处理记录的正文完整性、剩余次数和 `next_attempt_at`。只有到期的 `raw_persisted` 能条件更新到 `processing`。按[DEC-027](#设备模板绑定)在同一事务记录本轮首次绑定选择。写入处理者、开始时间和租约到期时间，清空两项调度时间，`processing_version` 与 `attempt_count` 各加一。提交确认后才在事务外解析。只有成功领取才计次。收到通知、扫描、续租和领取失败本身均不计次。领取结果未知时先查证本次身份和代次，不能确认就放弃本次计算。
4. **续租与回收。** 续租必须匹配原始 ID、归属、`processing`、处理者和代次，且旧租约尚未到期。设总处理时限，续租不能超过该上限。续租失败或无法核实则停止本次写入。回收任务独立于 Pending，按到期时间与 ID 分批跳过已锁行，锁内重查 `lease_expires_at` 小于等于当前时间。过期按一次已领取的失败处理，记录 `PROCESSING_LEASE_EXPIRED`，还有预算则退避，否则提交处理死信。回收不再加次数。即使 Stream 条目已经消失也能恢复。
5. **参数与运行。** P5 以实测的处理、入队和排队延迟确定正常窗口、补投间隔、Pending 空闲阈值、租期、续租周期及总时限。续租周期须短于租期，所有等待、批次和重试均有上限。消费组从可用历史起点接入，重启沿用现有进度。循环推进认领游标，遇已裁剪条目由数据库扫描兜底。优雅退出停止新领取，在退出预算内完成处理，未完成者保留恢复路径。

#### 处理事务与确认

**T3 提交。** 用短事务锁定同一原始行，核实 ID、租户、设备、处理状态、处理者、领取代次和未过期租约。若已有绑定引用，按原始行固定的绑定复核模板身份与版本，检查已有结果，最终状态更新仍须满足有效领取条件并恰好影响一行，否则整个事务回滚。解析和 Redis 请求均在事务外执行。过期的消费者不得提交、续租或代替新消费者 ACK。

| 处理结果 | 同一个数据库事务中的动作 | 提交后的消息处理 |
|---|---|---|
| 解析成功 | 插入标准事件及实际模板版本，原始行改为 `normalized` | 确认后 ACK |
| 数据缺陷 | 插入隔离记录与安全错误，原始行改为 `quarantined` | 确认后 ACK |
| 瞬时故障且有剩余次数 | 记录安全错误，回到 `raw_persisted`。按有上限的指数退避设置 `next_attempt_at`，下一次补投不得早于它 | 不 ACK，保留 Pending。提前到达的消息也不得越过退避 |
| 瞬时故障耗尽尝试次数或模板配置不可用 | 原始行改为 `dead_letter`，记录最后错误和时间，停止自动处理并告警 | 确认后 ACK |

- 退出 `processing` 时清除租约三项，保留代次。终态同时写 `processed_at` 并清空调度。次数上限含首次成功领取。数据库离线时不能登记失败或宣告死信，暂停领取、限速重连，恢复后复查已提交事实及过期租约。
- **ACK 前提。** T3 已确认提交符合 §5.1 的终态和结果，或重新查证终态、关联归属与结果完整一致。每条重复通知按自己的 Stream ID 确认。Redis ACK 结果未知时允许再次核验，不能撤销数据库结果。有效租约被占用、仍在退避或资格失效时不 ACK，后续 Pending 认领再检查。
- **异常核验。** 唯一冲突先回滚，提交结果未知则放弃原连接。用新连接向主库复核，确认终态才 ACK。未终结按正常领取或回收规则继续。记录缺失、归属异常、结果矛盾时禁止盲写或 ACK，限速告警并登记受控核验，保留待确认消息。不能从唯一冲突或 Pending 数量单独推断业务成功。
- **人工恢复。** P5-07 对处理死信提供受控恢复流程。先修复原因，明确操作者、租户、原始 ID、预期代次和原因。验证明确授权与租户可写，锁内复查死信、正文仍存在且未批准放弃恢复、无关联结果，原状态、次数、错误类别和操作结果写审计。成功审计与回到 `raw_persisted` 同事务，重置本轮次数、完成时间和错误，保留递增代次，设置两项调度时间为当前时间。重复申请、审计失败或授权不明不恢复。不可借用投递重试权限，未定义授权入口前禁止执行。隔离区重处理另见 `OPEN-008`。

**取舍。** 长事务持锁解析会占用数据库连接。只在最后依赖唯一约束会重复计算，且不能阻止旧处理者写入另一张结果表。短租约允许故障接管，代价是续租、回收与迟到提交检查。扫描按行分批，正确性不依赖全局 advisory lock。见[数据约束](DATA_MODEL.md#处理状态约束)和[故障矩阵](TEST_PLAN.md#原始日志故障矩阵)。

### 6.3 幂等

| 对象 | 幂等键 | 实现层 |
|---|---|---|
| 原始日志 | 平台生成的 `raw_event_id` | 主键 |
| 标准事件 | `raw_event_id`（一个原始日志只产出一个标准事件） | 数据库唯一约束与 T3 原始行复核 |
| 隔离记录 | `raw_event_id`（当前自动处理结果唯一） | 数据库唯一约束与 T3 原始行复核 |
| 投递记录 | `(event_id, destination_id)` 唯一 | 同一目标的重试复用原投递 ID |
| 投递尝试 | `(delivery_id, attempt_no)` 唯一 | 只区分尝试，不能拿尝试序号作下游去重键 |
| 模板版本 | `(template_id, version)` 唯一 | 数据库唯一约束 |

**禁止**：用原始日志内容哈希当全局唯一 ID（计划书 7.7 明确禁止——内容相同不代表同一事件，设备可能真的重发了两次）。

### 6.4 错误分类（决定进隔离还是重试）

| 类别 | 例子 | 处理 |
|---|---|---|
| 数据缺陷（不可恢复） | JSON 语法错、必填字段缺失、类型转换失败 | 写隔离区，`retryable=false`，ACK，不回队 |
| 配置缺陷（不可恢复，需人工） | 首次领取确认无绑定或配置无效、目标地址非法、凭证解密失败 | Processor 进入处理死信并告警，Dispatcher 按投递失败规则快速停止 |
| 系统瞬时故障（可恢复） | DB 连接失败、Redis 超时、部分下游 5xx / 超时 | Processor 按 §6.2 复核或退避，Redis 通知故障不消耗业务次数。下游按投递规则处理 |
| 下游语义拒绝（不可恢复） | 4xx 参数或认证错误 | 直接进投递死信并提示修配置 |

这条判定规则一旦实现，必须写进代码的单一函数（`classify_error`），不允许散落在各处 if-else。

### 6.5 背压与限流

| 位置 | 策略 | 过载行为 |
|---|---|---|
| Collector 单连接 | 最大消息长度、最大并发连接 | 超限拒绝连接 / 断开 |
| Collector 内存队列 | 同时限制记录条数和原始字节数 | TCP 暂停读取，UDP 丢弃并计数，HTTP 整请求拒绝 |
| HTTP 接入 | 限制请求大小、条数、速率与可用容量 | 超限 413，限流 429，写入资源不可用 503 |
| Processor | 单批消费条数上限 | 降低吞吐，积压上升并告警 |
| Dispatcher | 单目标并发与速率上限 | 单目标慢不拖垮其他目标 |

**以下均为首轮压测起点，尚未实测。** 每个 Collector 共用 10,000 条和 64 MiB 原始数据预算，任一将超限即停止接纳。按实际字节计费，等待、凑批、写入和短暂重试共用同一预算，不能取出队列后另建无界任务。HTTP 整请求预留，单条或单请求超过总字节预算时直接按超限拒收。连接缓冲、对象和驱动另占内存，64 MiB 不代表进程内存上限。

| 条件 | 限制与恢复 |
|---|---|
| 内存不足 | 立即安排未满批次写入。TCP 暂停读，容量足够且解除积压限制后再恢复。UDP 计数丢弃。HTTP 不部分入队，返回 503。不得创建无界等待协程 |
| PostgreSQL 写入失败 | 已明确回滚且可恢复的临时故障，保留原 ID，退避后最多重试一次，重新核验授权。不可恢复错误或重试耗尽时告警，Syslog 计数并放弃未提交记录，HTTP 依赖失败返回 503。结果未知按 §4.2 查证，不走回滚重试 |
| Redis 不可用或通知积压 | 继续向 PostgreSQL 提交。以主库中 `raw_persisted` 且 `enqueued_at IS NULL` 的行数作为保护信号，定期采样，不逐条计数。初始高水位 100,000 条，达到后按容量不足限制新输入。低于 80,000 条解除该限制。保留在途写入、补投和消费通道。该信号用于限流，不能证明实际投递状态或代表消费组总积压，不改变 §6.2 的补偿条件 |
| 退出 | 停止接收新输入，立即处理剩余批次。初始总期限 10 秒，到期停止等待，对未确认部分告警且不报成功。进程突然退出可能丢失尚在内存的输入，补偿扫描只恢复已经提交的记录 |

写入任务从安排写入起共用 5 秒初始期限，含等连接、锁、事务、退避与查证。期限内无法确认提交时按 §4.2 处理。停机时取任务与退出期限中较早者。上述限额、计时和水位均为设计值，P3 验边界，P8 以[真实压测](TEST_PLAN.md)校准。

### 6.6 保留策略（DEC-021）

#### 数据到期与清理

原 [DATA_MODEL §12](DATA_MODEL.md#保留期限) 的 30 天整行清理与 §7、§10 的非空外键及 90 天追溯冲突。直接删父行会被拒，级联会提前删除结果。V1 把正文与记录编号、处理状态分开保存。T1 同时提交两行。保留期内不改写正文，期满后优先清正文，标准事件和隔离记录继续引用元数据。指标按原始 ID 统计，不因正文缺失漏计。

| 操作 | 执行前提 | 不满足时 |
|---|---|---|
| 生成预览 | 先授权，正文未到期、存在且可安全提取 | 隐藏预览，禁止通过关键词、报告或缓存绕开 |
| 清正文 | 合法终态，无后续工作依赖原文，确认归属和处置依据 | 未完成、使用原文的投递或无法确定依赖时延期，登记原因并告警 |
| 确认重复消息 | 仍有 §5.1 的一致终态与结果，已清正文须有合法标记 | 缺正文且无标记、标记与正文同时存在、元数据缺失均走 §6.2 异常核验，不 ACK |
| 清整条链 | [各期限](DATA_MODEL.md#保留期限)均满足，投递明细、恢复与消息均已核清 | 任一不明则保留整条关联链，禁止级联或强制 ACK |

**投递与恢复。** P6 创建投递、领取重试、登记尝试及手动重试均按[相同锁序](DATA_MODEL.md#清理顺序)复查。发往下游前须先提交可见的待投递或重试状态，网络请求在事务外完成。在途期间不得标为已完成。逐目标核实无待生成、`pending`、`retrying` 或未结束尝试，汇总与明细一致才可最终清理。无投递要求须明确为 `not_required`。处理或投递死信、未解决隔离须先恢复完成或经授权明确放弃并留证。投递死信仍可能依赖原文时，正文延至整链清理，不得提前使手动重试不可用。放弃与清理共同复核并提交，后续不得重新激活。[DEC-023](#syslog-输出契约) 明确 Syslog 仅依赖标准事件与元数据，已合法清理正文时仍可投递和重试。其他依赖未明的任务继续保护正文。`OPEN-008` 不因清理引入新能力。

**迟到通知。** 仅最终删除元数据需要受控窗口。先确认上游可安全暂停，无法无损暂停时推迟窗口。暂停并排空可能产生通知的接入和补投，核实无在途写入、重放或待核验的提交。让消费组处理至固定的 Stream 末尾，暂停消费者并再次核对进度、未读与 Pending。V1 保守要求相关流各业务组已追平且无 Pending，期间禁止并发恢复、重建消费组或回放。无法证明、Redis 不可用或窗口超时就取消最终清理，恢复原运行状态并登记阻塞。只清正文无需暂停整条链。过期旧消息仍按 §6.2 核验，不能仅凭年龄确认。

**运行边界。** 只允许独立维护任务按授权范围、限量批次及时间预算执行，锁冲突跳过并复查。跟踪延期条数、最早到期时间和阻塞原因，安排复核，禁止静默无限延期。恢复备份后先核对保留策略、清理证据与 Redis 进度。见[验收矩阵](TEST_PLAN.md#数据保留验收)。

### 6.7 多目标投递与故障恢复（DEC-022）

#### 投递事务

每个阶段用短事务。先核对租户、授权与配置，再按 [DEC-021](DATA_MODEL.md#清理顺序) 锁原始行、标准事件、投递记录和尝试，同层按 ID 排序。涉及目标配置时在数据链之前按 ID 锁定并复核版本。候选扫描只读 ID，正式领取按锁序跳过已锁行并重查。锁内取 PostgreSQL 实际 UTC 时间。网络调用不持有数据库锁。

1. **确定目标。** 仅扫描 `routed_at IS NULL` 的标准事件。在一次一致读取中选出同租户、已启用且创建时间不晚于事件 `processed_at` 的目标。首次路由时的配置生效，后建目标不自动补发历史事件。锁内复核，目标集合或版本在本次读取与加锁之间发生冲突则回滚重选。将目标 ID 和版本写入各投递记录，连同路由时间、目标数、汇总一次提交。即使零目标也记录已路由。重启不重算已提交集合，新增目标不改变旧记录。停用租户不新建投递或领取。
2. **领取一个目标。** 从到期且未领取的 `pending/retrying` 选取。确认目标归属、启用、版本、该格式所需数据与剩余次数。目标停用、版本变化或必要配置不可用时停止自动发送，写安全原因和死信，不虚构网络请求。缺行或归属矛盾按异常核验处理。通过后写入处理者与固定租约，清空调度时间，累计尝试序号及本轮次数各加一，插入唯一 `in_flight` 明细。提交确认后才允许发送。扫描、锁冲突和人工调度均不计次。
3. **事务外发送。** 仅使用该次核验的配置。发送前再查租户、目标版本、当前领取和可用时间。租约须覆盖总请求超时与结果提交余量，不足则放弃本次发送并登记原因。禁止客户端自动重试或跟随重定向。每次领取最多发一次。发送前已知租户停用或配置变更则禁止发送，持有有效领取时结束本次明细并进入死信，已发出的请求无法撤回，按原尝试登记，后续领取重新核验。
4. **提交结果。** 复核归属、处理者、累计序号、未结束明细和未过期租约。条件更新必须恰好命中一条。结束明细、释放租约、更新状态和下次时间、递增记录版本、重算事件汇总同事务提交。迟到结果不得覆盖新尝试。HTTP 2xx 或 Syslog 本地发送成功计成功，后者不证明对端已存储。成功不再调度。
5. **中断恢复。** 扫描到期租约，锁内以 `lease_expires_at <= 当前时间` 为界，原尝试记 `unknown`，记录核验时间并释放租约，沿用已消耗次数。即使进程在发出前崩溃，也不能单凭这条明细断言未送达。按剩余预算退避或进死信，同事务递增版本并重算汇总。提交应答丢失时弃用旧连接，按业务键、序号和版本向主库查证。未证实领取前不发送，结果写入不明时只复核或重做受条件保护的回写，不直接再发。数据库不可用暂停领取，限速恢复。

**尝试预算。** `max_attempts` 含首次领取。最后一次成功仍计成功。超时、连接失败、Syslog 临时写入故障、DNS 解析失败、确认尚未发送但租期不足、HTTP 500/502/503/504 和结果未知在剩余次数大于零时退避，本轮第 n 次失败后等待 `min(backoff_max_ms, backoff_base_ms × 2^(n−1))`，计算先限幅避免溢出。其余非成功响应、认证、证书或配置错误快速停止。超时可知本端失败，无法据此判断下游是否收到。每次尝试独立追踪，支持幂等的 HTTP 目标在所有尝试中使用同一投递 ID 作为 `Idempotency-Key`。下游未支持或去重期限已过时仍可能重复。

**手动重试。** 依 [API §7](API_SPEC.md#手动重试契约) 复核版本与权限。等待退避时只提前到期，不重置预算。死信仅在授权确认后开启新一轮，重置本轮次数，累计序号与历史保留。目标版本不符须先停止自动投递，复核同一目标的新版本再由人明确确认，不能静默改投。人工请求与成功审计同事务，只排一次，自动任务照常竞争同一领取资格。

**取舍。** 原 §6.3 的两种唯一键混淆了投递和尝试，原 §5.2 也未覆盖首次即死信。逐条记录便于核对崩溃位置，代价是多一次领取写入及明细存储。同一事件的汇总更新短暂串行，实际发送可并行。租约保护平台内写入，无法撤销已经到达外部系统的副作用。

---

## 7. 解析引擎与模板

### 7.1 组件

```
processor/parsers/      JSON / KV / Syslog 解析器，统一 Parser 协议：parse(text, config) -> dict | ParseError
processor/normalizers/  字段映射：源字段 → 统一 Schema 路径，含类型转换与默认值
processor/validators/   必填校验、类型校验、枚举校验
processor/common/       错误分类、模板加载与缓存、时间解析（含 fallback 规则）
```

### 7.2 模板配置结构（受控格式，不执行代码）

模板 = `parser_type` + `parser_config`（解析阶段）+ `field_mappings`（映射阶段）+ `schema_version`。

- **不允许**在模板里执行任意脚本、Python 插件、正则 catastrophic backtracking 无法约束的表达式（需限定正则长度与超时）。
- 模板发布后不可变，修改必生成新版本（生命周期见 `PRODUCT_PLAN.md` 8.3）。
- 发布与绑定独立。发布锁定模板主行，串行更新版本状态。已被取代的版本仍可用于已有绑定和合法回滚。
- 管理面试解析仅处理用户提交的样例。按 API_SPEC §5.1 返回输入来源标记和过滤后的结果，前端保留本次输入。试解析不持久化业务数据，不向主链路入队。

#### 设备模板绑定

**DEC-027 · P4 管理绑定，P5 联验领取。** [决策依据](adr/ADR-010-device-parser-bindings.md) · [绑定表](DATA_MODEL.md#设备绑定历史) · [接口](API_SPEC.md#绑定与回滚契约)

1. 管理面按租户、设备、目标模板顺序锁定并复核权限、归属与状态。设备行取 `FOR UPDATE`，目标模板主行取 `FOR SHARE` 与发布互斥。锁后重查当前绑定并比对客户端预期。普通切换只选 `published`，回滚只选本设备曾合法绑定且仍可读的已发布版本，含 `superseded`。原记录只关闭一次，另插新记录，成功审计同事务提交。失败全部回滚。
2. T1 不选版。T2 先从主库查候选归属，依次对租户、设备取 `FOR SHARE`，再锁原始行并复核归属与领取条件。按 READ COMMITTED 在取得设备锁后用新语句读绑定，避免等锁前的旧快照。当前绑定的读取与切换由同一设备行串行裁决。持锁到提交，清理和回收不得从原始行反向等待设备锁。
3. 锁内 `attempt_count=0` 且未固定绑定时按设备、租户读取唯一当前绑定，把其 ID 写入 `raw_events.parser_binding_id`，与领取计数同事务提交。事务回滚则没有选版。已领取过的自动重试只查原 ID，允许历史行已关闭。即使首次查明确无绑定，也保留空值，重领时不得因后来补绑而换版。
4. 首次确定无绑定按 `TPL_NOT_FOUND`，规则非法按 `TPL_CONFIG_INVALID`，均按 §6.2 走 T3 处理死信并告警。仅输入缺陷进隔离。查库失败不能等同于未绑定，领取前失败不计次，领取后按瞬时故障处理。已引用行缺失、归属不符或多条当前记录走异常核验，禁止盲写或 ACK。
5. 标准与解析隔离结果从固定绑定写入模板 ID 和版本，不向统一事件增加字段。P5-07 若获授权恢复，原绑定存在则保留并复核，禁止隐式换版。原先无绑定时须先补绑，恢复后首次 T2 才可选版。授权入口未定前不执行，隔离重处理仍见 `OPEN-008`。

### 7.3 统一事件 Schema（V1 有限子集）

字段集以 `PRODUCT_PLAN.md` 8.4 为准（`tenant_id` / `device_id` / `event_id` / `raw_event_id` / `schema_version` / `parser_template_id` / `parser_template_version` / `event_category` / `event_type` / `event_action` / `source.*` / `destination.*` / `observer.name` / `message` / `@timestamp` / `received_at` / `event_data`）。

- 未映射成功的原始字段一律保留在 `event_data`，禁止丢弃。
- `@timestamp` 缺失时的 fallback（用 `received_at`）必须标记来源，例如 `event_data._time_source = "fallback_received_at"`。

---

## 8. 可观测性

### 8.1 指标清单（Prometheus）

| 进程 | 指标 | 类型 |
|---|---|---|
| collector | `collector_received_total{protocol}` | counter |
| collector | `collector_receive_errors_total{protocol,reason}` | counter |
| collector | `collector_oversize_total` | counter |
| collector | `collector_active_connections` | gauge |
| collector | `collector_queue_depth` | gauge |
| collector | `collector_queue_bytes`（与条数同口径，含在途原始字节） | gauge |
| collector | `collector_batch_size{protocol}` / `collector_batch_wait_seconds{protocol}`（批次条数及首条至安排写入的等待时间） | histogram |
| collector | `collector_enqueue_failures_total` | counter |
| processor | `processor_consumed_total` / `processor_parse_success_total` / `processor_parse_failed_total` | counter |
| processor | `processor_processing_seconds`（P50/P95/P99） | histogram |
| processor | `processor_pending_messages` / `processor_pending_oldest_age_seconds` | gauge |
| dispatcher | `dispatcher_delivery_success_total{destination}` / `_failed_total{destination,reason}` | counter |
| dispatcher | `dispatcher_retry_total` / `dispatcher_dead_letter_total` | counter |
| dispatcher | `dispatcher_delivery_seconds{destination}` | histogram |
| 系统 | `pg_stat_activity` 连接数、慢查询；Redis 内存 / 连接 / AOF 状态；进程 CPU/内存 | gauge |

命名一旦定稿即为契约，改名需同步 `TEST_PLAN.md` 与 Grafana 面板。 日志安全规则同样适用于指标标签。`protocol`、`reason` 和 `destination` 使用受控的协议、原因码与目标类型，禁止填入 URL、目标名称或异常文本。

### 8.2 结构化日志字段

**DEC-018 · 待实现**　四个进程共用以下运行日志字段。仅从已校验的上下文构造记录，完整取舍与失败路径见 [ADR-007](adr/ADR-007-safe-logging-and-errors.md)。

| 字段 | 何时提供 | 来源与约束 |
|---|---|---|
| `timestamp`、`level`、`service` | 必填 | UTC ISO 8601、预设级别、启动时确定的 backend / collector / processor / dispatcher。每条记录都要有服务名 |
| `operation` | 必填 | 固定操作名，最多 64 个 ASCII 字符。将已有固定事件名映射到此字段，不接受自由文本 |
| `request_id` | HTTP 正常记录与错误记录 | [API_SPEC §1](API_SPEC.md) 校验或生成的有效请求 ID，最长 64 字符。独立兜底事件省略此项 |
| `trace_id` | 请求或处理尝试内 | 服务端生成的 UUID，异常时沿用，进程启停等无上下文事件省略 |
| `tenant_id`、`device_id`、`raw_event_id`、`event_id` | 对象已核实时 | 只取已授权上下文或可信业务记录中的 UUID。未确定归属时省略 |
| `route`、`status_code` | HTTP 有对应结果时 | 已登记的固定路由模板或 `unmatched`，状态码为 100–599 的整数 |
| `error_code`、`duration_ms` | 错误、计时完成时分别提供 | 登记的固定错误码，最多 64 个 ASCII 字符。耗时为有限非负数，单位毫秒 |

运行日志只允许一层标量字段，单条记录不展开数组或对象。对未知字段和异常上下文不执行字符串转换。调用日志时不拼接输入。上下文按请求或单次处理绑定和恢复。跨进程通过已有事件 ID 关联。禁止以请求、追踪或对象 ID 作为指标标签。

**日志安全（DEC-015）**　代理与应用仅记录允许的元数据，使用固定路由模板，校验请求 ID。禁止写入凭证及其摘要、请求与响应原文、Cookie、查询串、样例和日志正文。异常使用安全错误码和定位信息，禁止直接序列化异常上下文。结构化日志过滤器和异常路径测试仍待 P0.6-06 实现。

应用与异常处理器、标准日志、Uvicorn、驱动和代理各自核验输出。过滤失败仅保留固定安全事件，输出不可用时限制失败影响，不改变已确定的业务结果。必需审计仍遵守 §9.4 的事务要求。原始事件、审计和运行日志的用途不得混用。

### 8.3 质量指标口径

| 指标 | 分子 | 分母 | 注意 |
|---|---|---|---|
| 解析成功率 | `NORMALIZED` 数 | 已完成解析数（`NORMALIZED + QUARANTINED`） | 分母不含未处理 |
| 隔离率 | `QUARANTINED` 数 | 同上 | |
| 投递成功率 | 窗口内投递记录当前为 `delivered` 的条数 | 同一窗口创建的全部投递记录，每个事件与目标组合计一次 | 含待投递、重试与死信。无记录时为 null |
| 处理延迟 | `processed_at - received_at` | — | P50/P95 |
| 投递延迟 | `delivery_records.delivered_at - delivery_records.created_at` | — | 仅成功目标，含排队和退避 |

所有指标必须带时间范围与租户范围；报告里必须写清口径，不允许只给一个百分比。

按租户和投递记录 `created_at` 选取 UTC 左闭右开区间，在同一查询快照统计，可按目标分组。重试次数取这些记录的累计尝试中序号大于 1 的条数，死信数取当前死信记录数。结果随恢复变化，报告标注统计时点。三个目标各成功、重试、死信一个时为 1/3，页面显示 33.33%。进程计数器记录运行期间发生的动作，不能代替这一查询。

---

## 9. 安全架构

### 9.1 认证与令牌（`DEC-006` `DEC-007`）

采用**短期 Access Token + Refresh Token 轮转**，撤销状态存 PostgreSQL，**不引入 Redis 黑名单**。

| 项 | 取值 | 说明 |
|---|---|---|
| Access Token | JWT，有效期 **15 分钟** | 前端**仅存内存**（不写 localStorage / sessionStorage） |
| Refresh Token | 不透明随机串（≥256 bit，非 JWT），有效期 **7 天** | 由 HttpOnly Cookie 传输，服务端只存 **SHA-256 哈希** |
| 轮转 | 每次刷新签发新 refresh，旧 refresh **立即**置 `revoked`（`reason=rotated`），**无宽限窗口** | 新 token 沿用同一 `family_id`；见 `DEC-010` |
| 重放检测 | 已 `rotated` 的 refresh 再次被使用 → **吊销整个 family** | 判断为凭证泄漏，返回 `401 REFRESH_TOKEN_REUSED` + 审计；**终态，客户端不得自动重试** |
| 登出 | 撤销当前 refresh token | Access token 因短有效期自然失效，不单独撤销 |
| 本人改密、管理员重置、禁用、锁定 | 递增账户 `auth_version` 并撤销全部有效 refresh | 提交后发起的新请求拒绝旧 access，解锁或启用不会恢复旧令牌 |
| 哈希算法 | SHA-256（token 本身是高熵随机串，无需慢哈希） | 数据库只存 `token_hash`，泄露库也无法直接冒用 |

**刷新记录保留。** §9.1 的凭证有效期仍为 7 天。旧记录按单行到期删除会破坏双向引用和重放证据。按 [DEC-021](DATA_MODEL.md#清理顺序) 等到整族最晚到期再满 7 天，先锁用户、再锁整族复核，一次删除全族并提交审计。仍能查到的 `rotated` 记录先判重放，即使该行已过期。清理后查无记录按无效凭证处理。

**请求级校验**　Access Token 携带签名保护的 `auth_version` 和用途 `purpose`。校验签名与时效后，使用 PostgreSQL 中的当前账户状态和版本核对，缺少声明、版本过期或非 active 账户不放行。数据库不可用返回 503，不回退到只验签名。普通登出不改变版本，原 access 在无其他失效事件时仍可用至过期（最多 15 分钟）。保留 DEC-006 的时效与无 Redis 黑名单设计。

首次或重置后登录仅发 `purpose=password_change` 的 15 分钟受限 access，不创建刷新会话。只允许查看必要本人信息、本人改密和退出。后端同时核对用途与改密标记，受限会话不能因标记变化自动升级。下图为普通登录（`purpose=access`）和刷新流程。

```mermaid
sequenceDiagram
    participant B as 浏览器
    participant A as backend /auth
    participant P as PostgreSQL

    B->>A: POST /auth/login (username, password)
    A->>P: 核对账户与版本，提交登录审计与刷新记录
    A-->>B: access(15m) + Set-Cookie: refresh(7d, HttpOnly)
    Note over B: access 存内存；refresh 在 Cookie 中，JS 读不到

    B->>A: POST /auth/refresh（Cookie + X-CSRF-Token）
    A->>P: 按摘要定位，先锁账户再锁刷新记录并复核
    alt 记录有效
        A->>P: 同事务先插入同族新记录，再标记旧记录 rotated 并提交
        A-->>B: 新 access + Set-Cookie 新 refresh
    else 记录已是 rotated
        A->>P: 吊销该 family 的有效凭证并提交重放审计
        A-->>B: 401 REFRESH_TOKEN_REUSED（触发重新登录）
    end
```

### 9.2 Cookie 与 CSRF

Refresh Cookie 属性：

| 属性 | 值 | 理由 |
|---|---|---|
| `HttpOnly` | 是 | 禁止 JS 读取，降低 XSS 直接窃取 refresh 的风险 |
| `Secure` | 生产 `true`，本地 HTTP 开发 `false` | **必须由配置区分**，禁止把开发配置带到生产 |
| `SameSite` | `Lax`（跨站部署需求出现时再评估 `None` + 更严格 CSRF） | 阻断大多数跨站请求携带 Cookie |
| `Path` | `/api/v1/auth` | 浏览器在该路径及子路径携带，只有刷新与登出使用该 Cookie 认证 |
| `Max-Age` | 7 天（与 refresh 有效期一致） | |

**CSRF 防护（不能只靠 HttpOnly）**：`SameSite=Lax` 已经挡住多数跨站 POST，但不覆盖所有场景（跨站子域、浏览器实现差异、未来改 `SameSite=None`）。因此 Cookie 认证的接口（`/auth/refresh`、`/auth/logout`）必须同时满足：

1. **校验 `Origin`（缺失时退化为 `Referer`）**，与配置的允许来源比对，不匹配直接 403。
2. **双提交 CSRF token**：普通登录时额外下发一个非 HttpOnly 的 `csrf_token` Cookie，前端读取后在请求头 `X-CSRF-Token` 回传；服务端比对二者是否一致。
3. 仅带 Cookie 而无 CSRF 头 → `403 CSRF_TOKEN_INVALID`。

注意：`/api/v1` 其余接口用 `Authorization: Bearer`（access token 在内存，浏览器不会自动携带），**天然不受 CSRF 影响**——这也是选择"access 走内存、refresh 走 Cookie"的原因之一。

### 9.3 授权

- 每次请求以认证身份读取当前有效的 `tenant_members`、`user_roles` 和角色权限。按 [API_SPEC §1.6](API_SPEC.md) 区分本人、平台、集合和目标租户。无成员且无平台权限者只能访问本人接口。授权依赖异常时拒绝访问。
- 路径或查询参数仅选择目标。资源 ID 在可见范围内解析，按实际归属重算权限，关联资源逐一核对。请求体声明租户归属返回 400，写入只取服务端上下文中的 `tenant_id`。
- 平台访问要求平台角色和操作权限，不能只看 `is_platform_admin`。跨租户访问写审计，跨租户事件列表另需 `event:read:all`。停用租户只允许按原权限读取历史。
- 成员移除或角色变更提交后，下次请求立即重查。标签页独立选择目标，`/auth/me` 的权限并集只用于界面展示。切换租户不触发令牌轮转，§9.1、§9.5 继续生效。
- [DEC-024](#414-入站端点归属) 区分两次校验。登记、读取和修改端点按管理权限执行。Collector 只从已核验的端点关联取得租户与设备，不能从日志内容推导授权。
- [DEC-026](#事件列表分页) 的游标只标记排序位置。权限、脱敏、到期与跨租户审计逐请求执行，禁止从游标恢复旧权限。

### 9.4 其他

1. 密码只存带盐 Argon2id 哈希。按 §5.3 处理登录、强制改密、禁用与锁定，不回显凭证。
2. 生产管理面与 Webhook 必须通过 HTTPS 接入，禁止公网绕过 TLS 终止层。仅受控本地开发可用 HTTP。Syslog TLS 仍为 V1 可选增强。
3. 下游凭证加密存储，密钥来自环境变量，不进仓库。管理响应只展示是否已配置。登录、刷新成功时按 §9.1–9.2 签发令牌，其他响应不得回显。
4. 仅接收登记并启用的设备，按 §4.1.4 核对 `devices.source_ip_allowlist` 及接入开关。
5. 审计：登录成功/失败、登出、刷新重放检测、租户变更、成员变更、设备启停、模板发布/回滚、目标变更、手动重试、数据导出，全部写 `audit_logs`。
6. 容器：非 root 运行、不挂载 docker.sock、数据库与 Redis 不暴露公网端口。
7. 管理接口按 §9.3 授权后再过滤输出。正文保存期间不可改写，到期按 §6.6 停止展示，列表、详情和隔离区只提供最多 512 字符的脱敏预览。按字段、类型和取值过滤嵌套数据，失败则隐藏。搜索、试解析、审计和导出遵守同一边界，见 [ADR-004](adr/ADR-004-sensitive-data-boundary.md)。

**审计的事务边界（DEC-016）**

| 场景 | 提交顺序与失败处理 |
|---|---|
| 敏感变更成功 | 业务状态、必要的凭证撤销与成功审计同事务提交。审计失败则回滚，不返回成功或签发凭证 |
| 密码错误、权限拒绝、重放 | 将拒绝作为已判定的业务结果，先提交适用的计数、锁定、撤销和失败审计，再发送 401 或 403 |
| 业务异常已使事务失败 | 先回滚，再以独立事务追加脱敏失败审计。不能复用已失败的事务，也不能留下虚假成功记录 |
| 必需审计或数据库不可用 | 停止受保护操作，返回 503 并告警。不宣称未提交的锁定、撤销或审计已生效 |

同一账户的登录、改密、刷新及状态变更按用户行串行复核，刷新时再锁令牌行。角色或成员变更与敏感在途写入须锁定对应授权依据并复核，避免先检查后撤权仍能提交。P1-01 建表，P1-15 提供写入服务，P1-03 消费该服务。P7 才提供管理查询。

### 9.5 前端会话协调（`DEC-010`）

严格轮转把"并发刷新"变成了必须由客户端解决的问题：Refresh Cookie 是**浏览器级共享**的，多标签页同时刷新会命中已被轮转的 token，导致整族吊销、用户被踢出。

因此前端必须实现四层协调（详见 [adr/ADR-001](adr/ADR-001-refresh-single-flight.md)）：

| 层 | 机制 | 作用 |
|---|---|---|
| L1 | 模块级 `refreshPromise` + `generation` 世代号 | 普通会话 access 过期时同标签共用一次刷新 |
| L2 | Web Locks（`navigator.locks`） | 跨标签页互斥，同一时刻仅一个刷新在飞 |
| L3 | BroadcastChannel | 广播刷新结果（access token + generation）与登出事件 |
| L4 | 降级：软锁（意向广播 + `localStorage` 时间戳 + 抖动）→ 仅抖动 | 无 Web Locks / 无 BroadcastChannel 时兜底 |

约束：

- 拿到 L2 锁后**必须复核 `generation`**，已被别的标签刷新过则直接复用，不再发请求（否则退化为串行轮转）。
- **不允许**为规避并发而放宽服务端判定；`REFRESH_TOKEN_REUSED` 是终态，只登出不重试。
- 受限会话不刷新。改密成功、收到 `AUTH_TOKEN_REVOKED` 时清空对应会话并通知同源标签，丢弃旧会话迟到响应，禁止自动重登。前端 `generation` 只用于协调，不能替代后端认证版本。
- Web Locks 依赖安全上下文，浏览器还须分别检测 Web Locks 与 BroadcastChannel。生产必须使用 HTTPS，非安全上下文的降级只作受控开发与测试。
- 降级模式仍有"两标签同时刷新 → 强制重登"的残留风险，必须在运维文档中如实说明，不得宣称"完全支持多标签"。

---

## 10. 部署拓扑

**当前开发栈**　[Compose](../deploy/docker-compose.yml) 仅定义 PostgreSQL（127.0.0.1:5432）、Redis（127.0.0.1:6379）和可选启动的 backend（8000:8000，未限制回环）。前端开发服务器在宿主机单独启动，默认 5173。以下为 V1 目标拓扑，全栈尚未验证。

```mermaid
flowchart TB
    subgraph HOST["单台 Linux 主机 / Docker Compose"]
        NG["nginx :8080<br/>静态站点 + /api/v1 反代"]
        BE["backend :8000"]
        CO["collector<br/>Syslog 按协议分配接收端口<br/>Webhook 内部示例 :8081"]
        PR["processor（无对外端口）"]
        DI["dispatcher（无对外端口）"]
        PG[("postgres :5432 内网")]
        RD[("redis :6379 内网")]
        PROM["prometheus :9090"]
        GRAF["grafana :3000"]
        NG --> BE
        BE --> PG
        BE --> RD
        CO --> PG
        CO --> RD
        PR --> PG
        PR --> RD
        DI --> PG
        DI --> RD
        PROM --> BE
        PROM --> CO
        GRAF --> PROM
    end
    DEV["客户设备"] -->|受控 Syslog| CO
    DEV -->|HTTPS Webhook| NG
    NG -->|受信代理转发| CO
    DI -->|HTTP / Syslog| SIEM["客户 SIEM"]
```

- 只向获授权的网络开放所需入口。Webhook 走 HTTPS 代理，禁止直达内部端口。Syslog 的外部目标与 Collector 接收端口按协议同号一一对应，禁止把多台设备的端口合并。PG / Redis 不出内网。见[部署核对](../deploy/README.md#接入端口核对)。
- 当前开发卷键为 `postgres-data`、`redis-data`。目标部署还需规划监控和日志存储。实际卷名按项目和挂载核对，备份策略见 DEVELOPMENT_PLAN 阶段 8。
- 每个服务提供 `healthcheck`，依赖关系用 `depends_on: condition: service_healthy` 控制启动顺序。该条件只约束启动时点，不能保证后续持续可用。`restart: unless-stopped` 不会仅因健康状态变为 `unhealthy` 就自动重启仍在运行的进程。

### 10.1 开发启动与就绪（DEC-019，待实现）

按 [ADR-008](adr/ADR-008-development-startup.md) 核验目标集合和归属。默认模式要求 postgres、redis 均运行且健康。`--with-api` 另要求 backend 健康且 `/readyz` 通过。现有 backend 容器健康检查使用 `/healthz`，仅证明进程能响应。应用凭证、迁移版本和数据恢复须另验。

依赖健康与 API 就绪各按独立截止时间等待。失败时保留现场，避免自动停止共享服务或删除卷。退出码见 [scripts/README](../scripts/README.md#退出码契约)。构建上下文、固定名称与旧卷风险见 [部署说明](../deploy/README.md#开发环境故障恢复)。

---

## 11. 待决事项与决策记录

### 11.1 待决事项（阻塞对应阶段，未定稿前不得自行拍板）

本章待决项已全部定稿。其余跨阶段事项见[开发计划 §2](DEVELOPMENT_PLAN.md)。

### 11.2 决策记录（已定）

| ID | 决策 | 背景 | 代价 / 限制 | 日期 |
|---|---|---|---|---|
| `DEC-001` | 管理面采用模块化单体，数据面三个独立进程，不拆微服务 | 私有化单机部署，数据规模可控 | 单进程内无法按模块独立扩容 | 2026-12-08（沿用计划书原则） |
| `DEC-002` | 消息流用 Redis Streams 而非 Kafka | 部署简单，V1 吞吐不需要 Kafka | 无分区并行、无长期日志留存，重度积压需人工介入 | 同上 |
| `DEC-003` | 先持久化 raw_event 再入队，Redis 失败靠补偿扫描收敛 | 数据库与 Redis 无跨系统事务 | 窗口内处理延迟增大；需额外扫描任务与并发领取保护 | 同上 |
| `DEC-004` | V1 原始日志与标准事件同库（PostgreSQL），不做时序库 | 减少组件数量 | 大表需评估分区，查询性能受单库限制 | 同上 |
| `DEC-005` | 文档体系拆分：PRODUCT_PLAN 只放产品范围，技术细节进专项文档 | 单文件 1481 行难以维护与同步 | 需遵守同步矩阵，否则文档漂移 | 2026-12-08 |
| `DEC-006` | 认证采用 15 分钟 access + 7 天 refresh 轮转，refresh 撤销状态存 PostgreSQL，**不用 Redis 黑名单** | access 短有效期已能控制风险；P0 不必为认证引入 Redis 依赖（原 `OPEN-003`） | 登出后已签发 access 仍有 ≤15 分钟可用窗口，须写入运维文档；refresh 表需定期清理 | 2026-12-08 |
| `DEC-007` | Access Token 存前端内存；Refresh Token 用 HttpOnly Cookie（`SameSite=Lax`、`Path=/api/v1/auth`、生产 `Secure`）+ Origin 校验 + 双提交 CSRF token | Vue 浏览器平台，HttpOnly 抗 XSS 窃取（原 `OPEN-009`） | 引入 CSRF 防护成本；本地 HTTP 开发需单独配置 Cookie 属性；跨站部署时需重评 `SameSite` | 2026-12-08 |
| `DEC-008` | V1 具备基础 IAM：用户创建/禁用、登录登出、角色与权限、用户角色分配、租户成员关系、平台管理员与租户用户权限区分；不做自定义权限表达式 | 多租户隔离是核心能力，不能后期补（原 `OPEN-011`） | 增加 P1 工作量；权限变更需审计；不做策略引擎，复杂授权需求需后续扩展 | 2026-12-08 |
| `DEC-009` | V1 预置 5 个角色：Platform Admin / MSSP Admin / Delivery Engineer / Operations Engineer / Customer Viewer | 原计划书为 4 个角色，MSSP 内部"管客户与成员"与"做交付"职责需分开 | 角色固定，租户无法自定义角色；角色→权限映射随功能增加需维护 | 2026-12-08 |
| `DEC-010` | **方案 A**：服务端严格轮转、**不设宽限窗口**；前端做四层会话协调（同标签单飞 / Web Locks 跨标签互斥 / BroadcastChannel 结果广播 / 降级软锁） | 多标签同时刷新会命中已轮转 token，导致整族吊销。详细论证见 [ADR-001](adr/ADR-001-refresh-single-flight.md) | 必须实现并测试前端协调层；非 HTTPS 部署会降级且存在强制重登的残留风险；跨浏览器无法协调（协议限制） | 2026-12-08 |
| `DEC-011` | 前端 E2E 用 **Playwright**，**V1 只要求 Chromium**；后端测试仍由 Pytest 负责，两者不互相替代；跨标签与降级验收不得用 Mock 冒充 | Web Locks / BroadcastChannel / Cookie 属性只在真实浏览器存在，jsdom 无法验证 | 新增前端测试运行器与约 150 MB 浏览器二进制；CI 时间上升；Safari/Firefox 行为未验证。详见 [ADR-002](adr/ADR-002-playwright-browser-e2e.md) | 2026-12-08 |
| `DEC-012` | 工程化形态：**单 Python 分发包**（`package-dir` 把 `backend/app` 映射为 `app`，`collector`/`processor`/`dispatcher` 各自成包）一次安装、四条启动命令；包管理器用 **pip + setuptools**（Python）与 **npm**（前端）；`app/core` 定位为**四进程共享基础设施层**，而非 backend 专属 | 私有化单机部署，四份依赖声明必然漂移；共享 config/logging/db 可避免重复实现 | 包名 `app` 与目录 `backend/app` 不同名，新人易混；工具链（ruff isort、IDE 索引）需显式声明第一方包；无 Python 锁文件 | 2026-12-08（P0 落地） |
| `DEC-013` | 项目定位为求职作品集，产品计划 §15 停用 | [项目章程 §8](PROJECT_CHARTER.md#8-决策记录) 保存原始决策 | 按可验证的工程能力安排投入，商业假设不参与优先级排序 | 2026-12-10 |
| `DEC-014` | 请求级选择目标，服务端按当前身份、授权范围与资源归属逐请求判权 | 多租户角色不同，令牌绑定会增加换发成本，会话保存目标会造成标签间干扰，见 [ADR-003](adr/ADR-003-tenant-authorization-context.md) | 每次校验成员、权限和关联归属，前端需隔离缓存 | 2026-12-13 |
| `DEC-015` | 凭证按用途限定传输和存储，管理端只展示安全预览 | 一次性回显、路径明文与前端遮盖均可能泄漏，见 [ADR-004](adr/ADR-004-sensitive-data-boundary.md) | 管理员需安全交付密码，Webhook 凭证遗失须替换，排障依赖元数据和受限预览 | 2026-12-13 |
| `DEC-016` | 账户状态、受限改密、按版本失效、有效成员唯一、审计先于登录 | 补齐 DEC-006 的敏感操作边界，避免拒绝结果因回滚丢失，见 [ADR-005](adr/ADR-005-account-lifecycle-and-audit.md) | 每次请求查库，关键写入需要串行复核，人工解锁需要恢复流程 | 2026-12-13 |
| `DEC-017` | PostgreSQL 测试按常规事务回滚、真实提交、空库迁移分开隔离 | 单连接回滚无法证明其他事务能看到提交结果。测试库核验与回收见 [ADR-006](adr/ADR-006-test-database-isolation.md) | 独立临时库需要资源管理权限与清理记录，重复迁移增加耗时。仅完成设计 | 2026-12-13 |
| `DEC-018` | 运行日志按字段和来源筛选，异常及探针按固定契约输出 | 只过滤应用日志会漏掉探针响应、框架和代理。按 [ADR-007](adr/ADR-007-safe-logging-and-errors.md) 区分请求与处理追踪 | 需逐个出口实测，原始异常细节减少，新增诊断字段要登记。设计待实现 | 2026-12-14 |
| `DEC-019` | 分阶段启动，逐项精确判断容器健康，API 模式加验就绪探针，失败保留资源 | 文本排除与固定等待存在误报风险，单靠容器存活无法证明应用可用。见 [ADR-008](adr/ADR-008-development-startup.md) | 需维护状态解析和超时，保留的资源须在重试前核对。未实测 | 2026-12-14 |
| `DEC-020` | 定稿 `OPEN-004`。T1 提交后入队，分批跳过锁行补投，T2 短租约与递增代次，T3 结果和终态原子提交，核实后 ACK | Pending 无法恢复数据库处理权。长事务占用连接，单靠唯一键无法阻止迟到写入，见 §6.2 | 需维护到期扫描、续租与死信恢复。至少一次可能重复计算，待 P3–P5 实测 | 2026-12-14 |
| `DEC-021` | [分离正文和元数据](#数据到期与清理)，到期按依赖顺序清理，刷新记录整族删除 | 父行提前删除与结果追溯冲突，逐行删除令牌会破坏重放核验 | 增加联表、维护窗口与超期跟踪，真实清理尚未验证 | 2026-12-14 |
| `DEC-022` | [多目标投递](#投递事务)按事件与目标唯一，保留每次尝试，复用租约并按明细汇总 | 避免双调度，统一 PRODUCT_PLAN §12.3 与架构 §8.3 的分母，修正 DR-04 | 需处理重复送达、版本冲突、历史明细和租约回收。P6–P8 待验证 | 2026-12-14 |
| `DEC-023` | 定稿 `OPEN-005`。[Syslog 输出契约](#syslog-输出契约) 采用 RFC 5424 与受控 JSON，TCP 按字节计长，UDP 一报一条 | 原样转发依赖已到期正文并扩大敏感数据暴露。CEF 需要额外映射且有字段损失 | 下游须支持本项目的分帧和 JSON 字段子集。超长拒发，明文传输受限，仅确认本地发送。待 P6 验证 | 2026-12-14 |
| `DEC-024` | 定稿 `OPEN-001`。采用 B + C，每台设备在每种 Syslog 协议下独占接收端口，显式绑定端点。Webhook 用独立凭证摘要 | A 依赖共享端口下的源 IP，无法区分共用出口的设备，也与端口唯一约束冲突 | 占用更多端口，需部署映射、来源隔离与[写入前复核](#414-入站端点归属)。待 P2、P3、P8 验证 | 2026-12-14 |
| `DEC-025` | 定稿 `OPEN-002`。采用 B，[Syslog 小批量写入](#原始日志批量写入)，Webhook 每请求一个事务 | 逐条提交增加事务次数。本地 spool 还要处理敏感正文副本、磁盘耗尽、重放和清理 | 未提交的数据可能随进程退出而丢失。条数、时间和容量待 P3、P8 验证 | 2026-12-15 |
| `DEC-026` | 定稿 `OPEN-010`。配置用页码，四类事件列表用[时间与 ID 游标](#事件列表分页) | 深页 OFFSET 需跳过前面的记录，写入可能改变位置。只用时间会漏掉同一时刻的记录 | 无任意跳页与精确总数，需相应索引、游标签名和前端历史。跨页没有固定快照，性能待验证 | 2026-12-15 |
| `DEC-027` | 定稿 `OPEN-006`。采用[独立绑定历史与首次领取固定版本](#设备模板绑定) | 设备两列无法还原回滚路径，每次重试重选会改变规则，T1 选版会耦合接入与解析 | 多一张表、一次查找与设备锁竞争，需验证并发及故障恢复 | 2026-12-16 |

---

## 12. 演进路线（非 V1 范围，仅记录方向）

| 触发条件 | 演进动作 | 前置条件 |
|---|---|---|
| 单机 PostgreSQL 写入成为瓶颈 | `raw_events` / `normalized_events` 按时间分区 → 冷热分层 / 归档到对象存储 | 有真实压测数据证明瓶颈位置 |
| 队列积压恢复时间不可接受 | Redis Streams → Kafka / Redpanda | 已能说明分区键与消费者组语义 |
| 单进程 CPU 打满 | 多 collector / processor 实例横向扩展（无状态化改造） | 状态已全部外置到 PG/Redis |
| 需要去重与精确一次 | 引入源端事件 ID 契约 + 下游幂等键支持 | 客户设备与 SIEM 能配合 |

任何演进都必须先在本文档新增决策记录，再改代码。不允许"边写边试"。

---

## 变更记录

| 日期 | 版本 | 变更 | 关联 |
|---|---|---|---|
| 2026-12-16 | V1.19 | DEC-027 关闭 OPEN-006，明确首次领取选版与切换锁序 | P4、P5 设计，未实现 |
| 2026-12-15 | V1.18 | DEC-026 关闭 OPEN-010，规定逐页授权和查询边界 | P3–P8 设计，未实现 |
| 2026-12-15 | V1.17 | DEC-025 定稿 OPEN-002，补充批次、容量和停机规则 | P2、P3、P5、P8 设计，未实现 |
| 2026-12-14 | V1.16 | DEC-024 定稿 OPEN-001，明确接收端口、来源核验和写入前复核 | P2、P3、P8 设计，未实现 |
| 2026-12-14 | V1.15 | DEC-023 定稿 OPEN-005，规定 Syslog 载荷、编码、字节上限和失败语义 | P6、P8 设计，未实现 |
| 2026-12-14 | V1.14 | DEC-022 明确逐目标投递、尝试租约、状态汇总与指标口径 | P4、P6–P8 设计，未实现 |
| 2026-12-14 | V1.13 | DEC-021 明确正文双写、受保护任务、清理窗口与整族保留 | P1–P8 设计，未实现 |
| 2026-12-14 | V1.12 | DEC-020 明确扫描、租约、原子提交、异常复核及处理死信 | P3–P5 设计，未实现 |
| 2026-12-14 | V1.11 | §10、§11.2 登记 DEC-019，区分开发栈与目标拓扑、存活与就绪 | P0.6-06-C |
| 2026-12-14 | V1.10 | §8.2 和 §11.2 登记 DEC-018，补充运行日志字段、关联方法和失败处理 | P0.6-06-B |
| 2026-12-13 | V1.9 | §11.2 登记 DEC-017 测试隔离决策，业务事务语义不变 | P0.6-06-A |
| 2026-12-13 | V1.8 | §5.3、§9、§11.2 同步账户状态机、授权版本与事务边界 | P0.6-05 |
| 2026-12-13 | V1.7 | §4、§7–10、§11.2 对齐凭证保护、试解析、日志与 HTTPS 限制 | P0.6-03 |
| 2026-12-13 | V1.6 | §3、§9.3、§11.2 登记请求级授权上下文 DEC-014 | P0.6-02 |
| 2026-12-13 | V1.5 | §11.2 补录 DEC-013 的原始决策链接，架构与可靠性语义不变。 | P0.6-01 |
| 2026-12-08 | V1.4 | P0 落地：§2.1 补四进程启动命令与"单分发包、`app/core` 为共享基础设施"说明；新增 `DEC-012`（工程化形态）；文档状态改为"部分实现" | P0 / [P0_BASELINE](P0_BASELINE.md) |
| 2026-12-08 | V1.3 | 新增 `DEC-011`：前端 E2E 采用 Playwright（V1 仅 Chromium），后端仍由 Pytest 负责，Mock 不得冒充跨标签验收（详见 `adr/ADR-002`） | 依赖确认 |
| 2026-12-08 | V1.2 | 新增 §9.5 前端会话协调与 `DEC-010`（方案 A：严格轮转无宽限 + 四层协调 + 三级降级，详见 `adr/ADR-001`）；§9.1 轮转/重放行同步为"立即失效、终态不重试" | ADR-001 定稿 |
| 2026-12-08 | V1.1 | 第 9 章重写为完整安全架构：令牌轮转与重放检测（9.1）、Cookie 与 CSRF（9.2）、授权（9.3）；`OPEN-003` 定稿为 `DEC-006`，新增 `DEC-007` `DEC-008` `DEC-009`（IAM 范围与 5 个预置角色） | 决策评审 |
| 2026-12-08 | V1.0 | 首次建立，从 `PRODUCT_PLAN.md` 第 5/7/8 章拆分并细化进程拓扑、状态机、可靠性、待决事项 | 文档体系初始化 |
