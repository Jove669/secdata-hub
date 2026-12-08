# SecData Hub 技术架构设计

> 文档版本：V1.4
> 文档状态：**部分实现（P0 骨架已落地，业务逻辑未实现）**
> 最后更新：2026-12-08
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
        RAW[("PostgreSQL<br/>raw_events")]
        Q[("Redis Streams<br/>事件队列")]
        PROC["processor 进程<br/>解析 · 映射 · 校验"]
        QAR[("quarantined_events")]
        NE[("normalized_events")]
        DISP["dispatcher 进程<br/>路由 · 重试 · 死信"]
        DLR[("delivery_records")]
    end

    COL -->|1 先持久化| RAW
    RAW -->|2 后入队| Q
    Q -->|3 消费| PROC
    PROC -->|失败| QAR
    PROC -->|成功| NE
    NE -->|待投递| DISP
    DISP -->|记录每次尝试| DLR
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
| backend | `backend/` | Uvicorn + FastAPI | 认证、租户、设备、模板、事件查询、投递重试、指标、审计、报告 | 不接收日志正文、不做解析、不写 Streams |
| collector | `collector/` | asyncio 独立进程 | Syslog UDP/TCP、HTTP 监听；framing；来源识别；长度与速率限制；原始日志落库；入队 | 不解析业务字段、不做字段映射 |
| processor | `processor/` | asyncio 独立进程 | 消费 Streams；加载模板版本；解析 + 映射 + 校验；写标准事件或隔离；更新 raw 状态；ACK | 不改模板配置、不发下游 |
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
| Auth | 登录、Token 签发与刷新、当前用户 | `users` |
| IAM | 用户、角色、权限、成员关系 | `users` `roles` `permissions` `user_roles` `role_permissions` `tenant_members` |
| Tenant | 租户生命周期（创建、停用、软删） | `tenants` |
| Device | 设备登记、状态、启用停用、健康视图 | `devices` `device_endpoints` |
| Ingestion | 接入端点配置、来源白名单、协议参数 | `ingestion_configs` `device_endpoints` |
| ParserTemplate | 模板 CRUD、版本、测试、发布、回滚、设备绑定 | `parser_templates` `parser_template_versions` |
| Destination | 下游目标与凭证（加密存储） | `output_destinations` |
| Delivery | 投递记录查询、手动重试 | `delivery_records` |
| Metrics | 质量指标聚合与查询 | 聚合查询 `raw_events` `normalized_events` `delivery_records` |
| Audit | 敏感操作审计写入与查询 | `audit_logs` |
| Report | 接入验收报告生成与导出 | 聚合 + `report_jobs`（可选） |

**分层约定**（`backend/app/`）：`api`（路由 + 参数校验）→ `services`（业务编排 + 事务边界）→ `repositories`（数据访问）→ `models`（ORM）。路由里不写 SQL，repository 里不写业务判断，service 不直接依赖 Request 对象。

**租户作用域**：由认证依赖解析出 `(user, tenant_ids, is_platform_admin)` 上下文，注入到每个请求；repository 层的方法签名强制携带 tenant 范围参数，不提供"不带租户条件"的查询方法（防止漏加条件）。

---

## 4. 数据面详细设计

### 4.1 Collector

内部结构：

```mermaid
flowchart LR
    U["UDP listener"] --> N["规范化<br/>去 BOM · 去尾换行 · 长度校验"]
    T["TCP listener<br/>framing 拆包"] --> N
    H["HTTP endpoint"] --> N
    N --> R["来源识别<br/>源 IP + 端口 → device_id"]
    R --> L["限流 / 背压<br/>有界队列"]
    L --> W["Raw Event Writer<br/>批量写入 raw_events"]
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
- 请求必须是**设备已登记且启用**才能接收，否则返回 4xx 并计数；不落无归属数据。
- 返回语义：`202 Accepted` 只代表**已持久化**，不代表已解析、已投递。这个语义差异必须在 `API_SPEC.md` 写清。

#### 4.1.4 来源识别（device_id 归属）

见第 11 章 `OPEN-001`，V1 未定稿。已确定的约束：识别失败的数据**不进入主链路**，而是按"未知来源"计数并以只读方式暴露给运维（是否落库为 `unmatched` 待定），绝不允许默认归属到某个租户。

### 4.2 原始日志写入与入队（一致性核心）

数据库写入与 Redis 写入**不是原子事务**，本项目采用「先持久化，后入队，失败靠补偿」：

```mermaid
sequenceDiagram
    participant C as Collector
    participant P as PostgreSQL
    participant R as Redis
    participant S as 补偿扫描
    participant X as Processor

    C->>P: INSERT raw_events (status=RAW_PERSISTED)
    P-->>C: raw_event_id
    C->>R: XADD stream {raw_event_id}
    alt Redis 写入成功
        R-->>C: OK
    else Redis 写入失败
        C->>C: 计数 + 结构化错误日志（数据已在库，不丢）
    end
    Note over P,S: 补偿扫描按周期捞取 status=RAW_PERSISTED<br/>且 updated_at 早于窗口阈值的记录
    S->>R: 重新 XADD
    X->>R: XREADGROUP 消费
    X->>P: 处理并更新 status=NORMALIZED / QUARANTINED
    X->>R: XACK
```

**必须满足的性质**

1. 消息里的 `raw_event_id` 是唯一业务关联键；不依赖 Redis 消息 ID 做业务判断（Stream 可能被裁剪）。
2. 重复入队是允许的（正常入队 + 补偿扫描可能撞车），**幂等由消费端保证**，不靠"保证只入队一次"。
3. 补偿扫描与正常入队可能并发，领取时必须用条件更新或行锁防止同一条被两个 worker 同时处理（见 6.2）。
4. Redis 完全不可用时：Collector 仍要能持久化（这是"不丢"的底座），入队失败进入计数与告警；**不允许因为 Redis 挂了就拒收日志**，除非队列积压超过明确阈值后按背压策略降级（见 6.5）。

### 4.3 Processor

```mermaid
flowchart LR
    A["XREADGROUP<br/>BLOCK 短周期"] --> B["claim / 重试消息"]
    B --> C["取 raw_event + 校验状态"]
    C -->|状态已终态| ACK1["直接 ACK<br/>（幂等，跳过）"]
    C --> D["加载绑定模板版本<br/>（内存缓存 + 失效）"]
    D --> E["解析 parse"]
    E -->|解析异常| Q["写 quarantined_events<br/>更新 raw=QUARANTINED"]
    E --> F["字段映射 + 类型转换"]
    F -->|映射/校验失败| Q
    F --> G["写 normalized_events<br/>绑定 template_version"]
    G --> H["更新 raw=NORMALIZED"]
    H --> I["XACK"]
```

要点：

- **模板版本必须固化**：处理时用「设备当前绑定版本」解析，并把该版本号写进事件。后续模板升级不影响已处理事件的可追溯性。
- 模板加载走内存缓存 + 版本号校验失效，避免每条日志查一次库；缓存失效策略必须可解释（阶段 4 定稿）。
- 处理成功后才 ACK。失败分为「数据本身有问题」（进隔离，ACK，不回队）与「系统暂时不可用」（不 ACK 或按重试策略重新入队），二者判定规则见 6.4。

### 4.4 Dispatcher

- 扫描 `normalized_events` 中 `DELIVERY_PENDING` 的事件，按 `output_destinations` 路由生成 `delivery_records`。
- 一个事件可对应多个目标 → 投递状态是**按 (event, destination) 维度**的，不是事件维度。这个粒度差异在 UI 与指标里都必须体现。
- 发送成功 → `DELIVERED`；可恢复失败 → 退避重试 → 超过上限 `DEAD_LETTER`。
- 下游凭证解密只在使用瞬间进行，不落日志、不进异常堆栈。

---

## 5. 状态机

### 5.1 原始日志处理状态（`raw_events.status`）

```mermaid
stateDiagram-v2
    [*] --> RECEIVED
    RECEIVED --> RAW_PERSISTED: 写入成功
    RAW_PERSISTED --> PROCESSING: 被消费者领取
    PROCESSING --> NORMALIZED: 解析成功
    PROCESSING --> QUARANTINED: 解析/校验失败
    PROCESSING --> RAW_PERSISTED: 系统错误回退重试
    NORMALIZED --> [*]
    QUARANTINED --> [*]
```

| 状态 | 业务含义 | 是否终态 |
|---|---|---|
| `RECEIVED` | 已收到，尚未持久化（仅内存/瞬时） | 否 |
| `RAW_PERSISTED` | 原始日志已落库，待处理 / 投递待重试 | 否 |
| `PROCESSING` | 已被某消费者领取并处理中 | 否 |
| `NORMALIZED` | 已生成标准事件 | 是 |
| `QUARANTINED` | 判定为不可解析，已进隔离区 | 是 |

### 5.2 投递状态（`delivery_records.status`）

```mermaid
stateDiagram-v2
    [*] --> DELIVERY_PENDING
    DELIVERY_PENDING --> DELIVERED: 下游 2xx / Syslog 发送成功
    DELIVERY_PENDING --> DELIVERY_RETRYING: 可恢复失败
    DELIVERY_RETRYING --> DELIVERED: 重试成功
    DELIVERY_RETRYING --> DELIVERY_RETRYING: 未达上限继续退避
    DELIVERY_RETRYING --> DEAD_LETTER: 超过最大重试次数
    DEAD_LETTER --> DELIVERY_RETRYING: 授权用户手动重试
```

**三条不允许混淆的语义**（这是产品计划书反复强调的点）：

1. 「收到」≠「持久化」≠「入队成功」≠「下游确认」。四个成功必须分开。
2. 「设备在线状态」与「数据处理状态」与「投递状态」是三套状态，页面和接口中都不得合并成一个 `status` 字段。
3. 状态变更必须留时间戳（`received_at` / `processed_at` / `last_attempt_at`），否则无法算延迟指标。

---

## 6. 可靠性设计

### 6.1 一致性边界

| 环节 | 保证级别 | 说明 |
|---|---|---|
| 设备 → Collector（UDP） | 尽力而为 | 物理上无法保证，文档与 UI 都不得承诺 |
| 设备 → Collector（TCP） | 连接内有序 | 断连可能丢尾部未读数据 |
| Collector → PostgreSQL | 单条 INSERT 成功即持久 | 批量写到内存未 flush 的部分在崩溃时丢失 → 见 `OPEN-002` |
| PostgreSQL → Redis | 最终一致 | 靠补偿扫描收敛，窗口内消息会延迟 |
| Redis → Processor | 至少一次 | 重复消费是常态，靠幂等消化 |
| Processor → normalized_events | 幂等 | 唯一约束 `(raw_event_id)` 防重复 |
| Dispatcher → 下游 | 至少一次，可能重复 | 下游不支持幂等键时存在重复投递，必须书面承认 |

### 6.2 补偿扫描与并发领取

- 扫描条件：`status = RAW_PERSISTED AND updated_at < now() - interval 'X'`（X 需大于正常处理延迟的 P99，避免和正常流程撞车）。
- 领取方式：**条件更新**（`UPDATE ... SET status='PROCESSING' WHERE id = ? AND status='RAW_PERSISTED' RETURNING id`）或 `SELECT ... FOR UPDATE SKIP LOCKED`。两者择一，见 `OPEN-004`。
- 扫描任务本身必须幂等、可并发多实例运行（用 PG advisory lock 或单实例调度），不得因为两个实例同时扫描就产生重复处理。
- 与正常入队并发时，重复消息由 Processor 的"状态已是终态则直接 ACK"分支吸收。

### 6.3 幂等

| 对象 | 幂等键 | 实现层 |
|---|---|---|
| 原始日志 | 平台生成的 `raw_event_id` | 主键 |
| 标准事件 | `raw_event_id`（一个原始日志只产出一个标准事件） | 数据库唯一约束 |
| 投递记录 | `(raw_event_id, destination_id, attempt_no)` 或 `(event_id, destination_id)` 唯一 | 数据库唯一约束 |
| 模板版本 | `(template_id, version)` 唯一 | 数据库唯一约束 |

**禁止**：用原始日志内容哈希当全局唯一 ID（计划书 7.7 明确禁止——内容相同不代表同一事件，设备可能真的重发了两次）。

### 6.4 错误分类（决定进隔离还是重试）

| 类别 | 例子 | 处理 |
|---|---|---|
| 数据缺陷（不可恢复） | JSON 语法错、必填字段缺失、类型转换失败 | 写隔离区，`retryable=false`，ACK，不回队 |
| 配置缺陷（不可恢复，需人工） | 模板不存在、目标地址非法、凭证解密失败 | 隔离或标记失败 + 告警，快速失败不无限重试 |
| 系统瞬时故障（可恢复） | DB 连接失败、Redis 超时、下游 5xx / 超时 | 不 ACK 或按策略重新入队，指数退避 |
| 下游语义拒绝（部分可恢复） | 4xx 参数错误 | 重试无意义 → 直接进死信并提示修配置 |

这条判定规则一旦实现，必须写进代码的单一函数（`classify_error`），不允许散落在各处 if-else。

### 6.5 背压与限流

| 位置 | 策略 | 过载行为 |
|---|---|---|
| Collector 单连接 | 最大消息长度、最大并发连接 | 超限拒绝连接 / 断开 |
| Collector 内存队列 | 有界（容量需配置） | 队列满 → 停止读取（TCP 自然反压）或丢弃并计数（UDP） |
| HTTP 接入 | 请求体大小 + 速率限制 | 429 |
| Processor | 单批消费条数上限 | 降低吞吐，积压上升并告警 |
| Dispatcher | 单目标并发与速率上限 | 单目标慢不拖垮其他目标 |

**无界队列 = 内存泄漏 + 崩溃**，任何队列都必须有明确容量与满时行为。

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
- 回滚 = 把设备绑定重新指向历史版本，不修改历史版本内容。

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
| collector | `collector_enqueue_failures_total` | counter |
| processor | `processor_consumed_total` / `processor_parse_success_total` / `processor_parse_failed_total` | counter |
| processor | `processor_processing_seconds`（P50/P95/P99） | histogram |
| processor | `processor_pending_messages` / `processor_pending_oldest_age_seconds` | gauge |
| dispatcher | `dispatcher_delivery_success_total{destination}` / `_failed_total{destination,reason}` | counter |
| dispatcher | `dispatcher_retry_total` / `dispatcher_dead_letter_total` | counter |
| dispatcher | `dispatcher_delivery_seconds{destination}` | histogram |
| 系统 | `pg_stat_activity` 连接数、慢查询；Redis 内存 / 连接 / AOF 状态；进程 CPU/内存 | gauge |

命名一旦定稿即为契约，改名需同步 `TEST_PLAN.md` 与 Grafana 面板。

### 8.2 结构化日志字段

`timestamp` / `level` / `service` / `trace_id` / `tenant_id` / `device_id` / `raw_event_id` / `event_id` / `operation` / `error_code` / `duration_ms`。

**禁止**：密码、Token、下游密钥、完整日志正文（默认截断到可配置长度且脱敏）。

### 8.3 质量指标口径

| 指标 | 分子 | 分母 | 注意 |
|---|---|---|---|
| 解析成功率 | `NORMALIZED` 数 | 已完成解析数（`NORMALIZED + QUARANTINED`） | 分母不含未处理 |
| 隔离率 | `QUARANTINED` 数 | 同上 | |
| 投递成功率 | `DELIVERED` 数 | 已产生投递记录数（按 event×destination 计） | 必须说明是尝试维度还是事件维度 |
| 处理延迟 | `processed_at - received_at` | — | P50/P95 |
| 投递延迟 | `delivered_at - delivery_pending_at` | — | 按目标分 |

所有指标必须带时间范围与租户范围；报告里必须写清口径，不允许只给一个百分比。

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
| 修改密码 / 禁用用户 / 锁定 | 撤销该用户**全部** refresh token | 强制重新登录 |
| 哈希算法 | SHA-256（token 本身是高熵随机串，无需慢哈希） | 数据库只存 `token_hash`，泄露库也无法直接冒用 |

**为什么不用 Redis 黑名单**：access token 只有 15 分钟窗口，撤销收益有限；refresh 撤销状态放 PG 即可满足需求，且 P0 不必为认证额外引入 Redis 依赖——Redis 只服务于数据面消息队列。代价是：登出后已签发的 access token 在剩余有效期内仍然可用（≤15 分钟），这一限制必须写进运维文档，不得宣称"登出即刻失效"。

```mermaid
sequenceDiagram
    participant B as 浏览器
    participant A as backend /auth
    participant P as PostgreSQL

    B->>A: POST /auth/login (username, password)
    A->>P: 校验用户 + 写 refresh_tokens(family_id, token_hash)
    A-->>B: access(15m) + Set-Cookie: refresh(7d, HttpOnly)
    Note over B: access 存内存；refresh 在 Cookie 中，JS 读不到

    B->>A: POST /auth/refresh（Cookie + X-CSRF-Token）
    A->>P: 按 token_hash 查记录
    alt 记录有效
        A->>P: 旧记录 revoked(rotated)；插入新 token（同 family_id）
        A-->>B: 新 access + Set-Cookie 新 refresh
    else 记录已是 rotated
        A->>P: 吊销该 family 全部 token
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
| `Path` | `/api/v1/auth` | 只在刷新/登出/登出相关路径发送，减少暴露面 |
| `Max-Age` | 7 天（与 refresh 有效期一致） | |

**CSRF 防护（不能只靠 HttpOnly）**：`SameSite=Lax` 已经挡住多数跨站 POST，但不覆盖所有场景（跨站子域、浏览器实现差异、未来改 `SameSite=None`）。因此 Cookie 认证的接口（`/auth/refresh`、`/auth/logout`）必须同时满足：

1. **校验 `Origin`（缺失时退化为 `Referer`）**，与配置的允许来源比对，不匹配直接 403。
2. **双提交 CSRF token**：登录时额外下发一个非 HttpOnly 的 `csrf_token` Cookie，前端读取后在请求头 `X-CSRF-Token` 回传；服务端比对二者是否一致。
3. 仅带 Cookie 而无 CSRF 头 → `403 CSRF_TOKEN_INVALID`。

注意：`/api/v1` 其余接口用 `Authorization: Bearer`（access token 在内存，浏览器不会自动携带），**天然不受 CSRF 影响**——这也是选择"access 走内存、refresh 走 Cookie"的原因之一。

### 9.3 授权

- RBAC（权限码）+ 租户作用域双重判定，两者**同时**满足才放行。
- `tenant_id` 只来自认证上下文（`tenant_members`），不接受客户端传入。
- 平台管理员跨租户访问需同时具备对应权限码，并写审计。
- 前端菜单按 `/auth/me` 返回的权限渲染，但**不承担权限终判**。

### 9.4 其他

1. 密码用 argon2id 哈希；失败次数超阈值锁定账户。
2. 传输：生产环境建议 TLS 终止在 Nginx；Collector 的 Syslog TLS 属于 V1 可选增强。
3. 存储：下游凭证用对称加密（密钥来自环境变量/KMS，不进仓库）；敏感字段在查询接口中默认脱敏。
4. 边界：仅接收已登记且启用设备的日志；来源 IP 白名单在接入配置中强制执行。
5. 审计：登录成功/失败、登出、刷新重放检测、租户变更、成员变更、设备启停、模板发布/回滚、目标变更、手动重试、数据导出，全部写 `audit_logs`。
6. 容器：非 root 运行、不挂载 docker.sock、数据库与 Redis 不暴露公网端口。

### 9.5 前端会话协调（`DEC-010`）

严格轮转把"并发刷新"变成了必须由客户端解决的问题：Refresh Cookie 是**浏览器级共享**的，多标签页同时刷新会命中已被轮转的 token，导致整族吊销、用户被踢出。

因此前端必须实现四层协调（详见 [adr/ADR-001](adr/ADR-001-refresh-single-flight.md)）：

| 层 | 机制 | 作用 |
|---|---|---|
| L1 | 模块级 `refreshPromise` + `generation` 世代号 | 同标签页 401 共用一次刷新 |
| L2 | Web Locks（`navigator.locks`） | 跨标签页互斥，同一时刻仅一个刷新在飞 |
| L3 | BroadcastChannel | 广播刷新结果（access token + generation）与登出事件 |
| L4 | 降级：软锁（意向广播 + `localStorage` 时间戳 + 抖动）→ 仅抖动 | 无 Web Locks / 无 BroadcastChannel 时兜底 |

约束：

- 拿到 L2 锁后**必须复核 `generation`**，已被别的标签刷新过则直接复用，不再发请求（否则退化为串行轮转）。
- **不允许**为规避并发而放宽服务端判定；`REFRESH_TOKEN_REUSED` 是终态，只登出不重试。
- Web Locks 与 BroadcastChannel 都要求 **secure context**：`http://内网IP` 部署会落到降级路径。所以"生产必须 HTTPS"是**功能前提**，不只是安全建议（`deploy/README.md`）。
- 降级模式仍有"两标签同时刷新 → 强制重登"的残留风险，必须在运维文档中如实说明，不得宣称"完全支持多标签"。

---

## 10. 部署拓扑

```mermaid
flowchart TB
    subgraph HOST["单台 Linux 主机 / Docker Compose"]
        NG["nginx :8080<br/>静态站点 + /api/v1 反代"]
        BE["backend :8000"]
        CO["collector :1514/udp :1514/tcp :8081"]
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
    DEV["客户设备"] -->|Syslog / HTTP| CO
    DI -->|HTTP / Syslog| SIEM["客户 SIEM"]
```

- 只有 `nginx`、`collector` 的接入端口、`grafana` 需要对客户网络开放；PG / Redis 不出内网。
- 卷：`pgdata`、`redisdata`、`grafana-data`、`logs`。备份策略见 `DEVELOPMENT_PLAN.md` 阶段 8。
- 健康检查：每个服务必须有 `healthcheck`，`depends_on: condition: service_healthy`，否则启动顺序竞态会导致首启失败。

---

## 11. 待决事项与决策记录

### 11.1 待决事项（阻塞对应阶段，未定稿前不得自行拍板）

| ID | 问题 | 影响 | 阻塞阶段 | 备选方案 |
|---|---|---|---|---|
| `OPEN-001` | 日志如何映射到 `device_id` | `device_endpoints` 表结构、Collector 分发逻辑、端口分配方式 | 3 | A. 端口 + 源 IP 联合定位（一端口可多设备，靠 IP 区分）；B. 一设备一端口（隔离简单，端口管理复杂）；C. 一设备一端点记录 + 显式 endpoint_id ↔ 监听器映射 |
| `OPEN-002` | `raw_events` 写入模式 | 吞吐/延迟 vs 崩溃丢缓冲 | 3 | A. 逐条 INSERT（低延迟，吞吐差）；B. 批量 flush（吞吐好，崩溃丢未 flush 数据）；C. 批量 + 本地 spool 兜底 |
| `OPEN-004` | 补偿扫描并发领取实现 | 重复处理概率、实现复杂度 | 5 | A. `UPDATE ... WHERE status='RAW_PERSISTED' RETURNING`；B. `SELECT ... FOR UPDATE SKIP LOCKED`；C. PG advisory lock + 单实例 |
| `OPEN-005` | Syslog 下游输出格式 | `dispatcher/outputs` 实现、字段映射方向 | 6 | A. 原样转发原始日志；B. 转发标准事件 JSON；C. CEF（SIEM 兼容好，字段有损） |

> 定稿后：把该行从本表移除，写入 11.2 决策记录，并同步更新受影响的专项文档。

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
| 2026-12-08 | V1.4 | P0 落地：§2.1 补四进程启动命令与"单分发包、`app/core` 为共享基础设施"说明；新增 `DEC-012`（工程化形态）；文档状态改为"部分实现" | P0 / [P0_BASELINE](P0_BASELINE.md) |
| 2026-12-08 | V1.3 | 新增 `DEC-011`：前端 E2E 采用 Playwright（V1 仅 Chromium），后端仍由 Pytest 负责，Mock 不得冒充跨标签验收（详见 `adr/ADR-002`） | 依赖确认 |
| 2026-12-08 | V1.2 | 新增 §9.5 前端会话协调与 `DEC-010`（方案 A：严格轮转无宽限 + 四层协调 + 三级降级，详见 `adr/ADR-001`）；§9.1 轮转/重放行同步为"立即失效、终态不重试" | ADR-001 定稿 |
| 2026-12-08 | V1.1 | 第 9 章重写为完整安全架构：令牌轮转与重放检测（9.1）、Cookie 与 CSRF（9.2）、授权（9.3）；`OPEN-003` 定稿为 `DEC-006`，新增 `DEC-007` `DEC-008` `DEC-009`（IAM 范围与 5 个预置角色） | 决策评审 |
| 2026-12-08 | V1.0 | 首次建立，从 `PRODUCT_PLAN.md` 第 5/7/8 章拆分并细化进程拓扑、状态机、可靠性、待决事项 | 文档体系初始化 |
