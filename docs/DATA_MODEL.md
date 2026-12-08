# SecData Hub 数据库详细设计

> 文档版本：V1.1
> 文档状态：**设计草案（未实现，无迁移脚本）**
> 最后更新：2026-12-08
> 上级索引：[INDEX.md](INDEX.md)　｜　架构依据：[ARCHITECTURE.md](ARCHITECTURE.md)　｜　实体来源：[PRODUCT_PLAN.md](PRODUCT_PLAN.md) 第 9 章

本文件是数据库的**唯一详细依据**。任何表结构变更（字段、类型、约束、索引、枚举值）都必须：先改本文件 → 再写 Alembic 迁移 → 迁移版本号回填到本文件对应的表说明。

---

## 1. 通用约定

| 项 | 约定 | 理由 |
|---|---|---|
| 数据库 | PostgreSQL 15+ | 需要 JSONB、部分索引、`FOR UPDATE SKIP LOCKED` |
| 命名 | 表名复数蛇形（`raw_events`），字段蛇形（`received_at`），索引 `idx_<表>_<列缩写>`，唯一约束 `uq_<表>_<列>`，外键 `fk_<表>_<目标>` | 可读、可批量管理 |
| 主键 | `id UUID PRIMARY KEY DEFAULT gen_random_uuid()` | 全局唯一、可跨实例生成；见 §13 决策 `DEC-D1` |
| 租户 | 所有业务表带 `tenant_id UUID NOT NULL`；外键尽量使用 `(id, tenant_id)` 复合键防止跨租户挂接 | 见 §6 约束策略 |
| 时间 | 一律 `timestamptz`，应用层写 UTC；`created_at` / `updated_at` 默认 `now()` | 避免时区漂移 |
| 软删除 | 配置类表用 `deleted_at timestamptz NULL`；事件类表**不做软删除** | 事件数据量大，软删会污染索引 |
| 状态字段 | 用 `varchar` + `CHECK` 约束，不用 PG 原生 enum | 原生 enum 增删值需 `ALTER TYPE`，迁移痛苦 |
| 扩展字段 | JSONB 仅用于结构不稳定的部分（`parser_config`、`config`、`event_data`）；**常用筛选字段必须有独立列** | 避免全表 JSONB 查询 |
| 命名风格 | 对外 API 用 camelCase，数据库用 snake_case，转换在 schema 层完成 | 前后端一致 |
| 审计 | 不在数据库层做通用 trigger 审计，由 service 层显式写 `audit_logs` | trigger 难以携带业务语义与 actor |

---

## 2. 实体关系总览

```mermaid
erDiagram
    users ||--o{ user_roles : has
    roles ||--o{ user_roles : assigned
    roles ||--o{ role_permissions : grants
    permissions ||--o{ role_permissions : in
    users ||--o{ refresh_tokens : holds
    refresh_tokens ||--o| refresh_tokens : rotates_to
    users ||--o{ tenant_members : joins
    tenants ||--o{ tenant_members : contains
    roles ||--o{ tenant_members : role_in

    tenants ||--o{ devices : owns
    devices ||--o{ device_endpoints : exposes
    devices ||--o{ ingestion_configs : configured_by
    parser_templates ||--o{ parser_template_versions : versions
    parser_template_versions ||--o{ devices : bound_to

    tenants ||--o{ raw_events : owns
    devices ||--o{ raw_events : produces
    raw_events ||--o| normalized_events : yields
    raw_events ||--o| quarantined_events : quarantined_as

    tenants ||--o{ output_destinations : owns
    normalized_events ||--o{ delivery_records : delivered_by
    output_destinations ||--o{ delivery_records : receives
    delivery_records ||--o{ delivery_attempts : attempts

    tenants ||--o{ audit_logs : scoped_to
    users ||--o{ audit_logs : acts
```

> 图中 `parser_template_versions ||--o{ devices` 表示「设备绑定到某个模板版本」，落地方式见 §5.3，当前设计为 `devices` 上的两个外键列（`OPEN-006` 待确认是否独立绑定表）。

---

## 3. 身份与权限域

### 3.1 `users`

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | |
| username | varchar(64) | NOT NULL, UNIQUE | 登录名，大小写敏感处理在应用层统一 |
| email | varchar(254) | NULL, UNIQUE | 可选 |
| password_hash | varchar(255) | NOT NULL | argon2id 或 bcrypt，绝不存明文 |
| display_name | varchar(64) | NULL | |
| status | varchar(16) | NOT NULL, CHECK in (`active`,`disabled`,`locked`), DEFAULT `active` | |
| is_platform_admin | boolean | NOT NULL DEFAULT false | 跨租户能力的快速判定标记；必须与 `user_roles` 中是否持有 `platform_admin` 角色**保持一致**（授权服务在授予/收回角色时同步维护） |
| last_login_at | timestamptz | NULL | |
| failed_login_count | smallint | NOT NULL DEFAULT 0 | 锁定策略用 |
| created_at / updated_at | timestamptz | NOT NULL DEFAULT now() | |
| deleted_at | timestamptz | NULL | 软删除，不允许物理删除有审计记录的用户 |

### 3.2 `roles` / `permissions`

| 表 | 字段 | 类型 | 约束 |
|---|---|---|---|
| roles | id | uuid | PK |
| roles | code | varchar(32) | NOT NULL UNIQUE，取值见 §3.6 预置角色 |
| roles | name | varchar(64) | NOT NULL |
| roles | description | text | NULL |
| roles | scope | varchar(16) | NOT NULL, CHECK in (`platform`,`tenant`)，DEFAULT `tenant`；平台级角色只出现在 `user_roles`，租户级角色只出现在 `tenant_members` |
| roles | is_system | boolean | NOT NULL DEFAULT false（系统内置角色不可删、不可改权限） |
| permissions | id | uuid | PK |
| permissions | code | varchar(64) | NOT NULL UNIQUE（如 `tenant:read`、`device:write`、`template:publish`、`delivery:retry`、`audit:read`） |
| permissions | resource | varchar(32) | NOT NULL（`tenant`/`member`/`device`/`ingestion`/`template`/`event`/`destination`/`delivery`/`metrics`/`audit`/`report`/`user`/`role`） |
| permissions | action | varchar(32) | NOT NULL（`read`/`write`/`delete`/`bind`/`test`/`publish`/`retry`/`export`） |
| permissions | description | varchar(128) | NULL |

`(resource, action)` 组合唯一。权限只做**能力判定**，租户范围由 `tenant_members` 另行判定，两者必须同时满足。

### 3.3 `user_roles`（平台级角色） / `role_permissions`

| 表 | 字段 | 约束 |
|---|---|---|
| user_roles | user_id, role_id | PK(user_id, role_id)，双 FK（仅 `roles.scope='platform'` 的角色可挂在此表） |
| role_permissions | role_id, permission_id | PK(role_id, permission_id)，双 FK |

### 3.4 `refresh_tokens`（`DEC-006` `DEC-007`）

Refresh Token 是**不透明随机串**，服务端只存 SHA-256 哈希。轮转 + 家族吊销防重放。

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | |
| user_id | uuid | NOT NULL FK→users | |
| token_hash | char(64) | NOT NULL **UNIQUE** | SHA-256 十六进制（token 高熵，无需慢哈希） |
| family_id | uuid | NOT NULL | 同一次登录派生出的 token 链共享；重放时整族吊销 |
| parent_id | uuid | NULL FK→refresh_tokens | 被它轮转替换的上一个 token，用于追溯链条 |
| issued_at | timestamptz | NOT NULL DEFAULT now() | |
| expires_at | timestamptz | NOT NULL | 签发 + 7 天 |
| revoked_at | timestamptz | NULL | 非空即无效 |
| revoked_reason | varchar(24) | NULL, CHECK in (`rotated`,`logout`,`password_change`,`user_disabled`,`reuse_detected`,`admin_revoke`) | 见 §11 |
| replaced_by_id | uuid | NULL FK→refresh_tokens | 轮转后指向新 token，便于排查 |
| user_agent | varchar(255) | NULL | 辅助识别异常会话 |
| ip_address | inet | NULL | |
| created_at | timestamptz | NOT NULL DEFAULT now() | |

索引：
- `uq_refresh_tokens_hash (token_hash)` —— 校验时唯一命中路径
- `idx_refresh_tokens_family (family_id)` —— 整族吊销
- `idx_refresh_tokens_user_active (user_id, expires_at) WHERE revoked_at IS NULL` —— 改密/禁用时批量撤销
- `idx_refresh_tokens_expiry (expires_at)` —— 过期清理任务

**规则**：

1. 校验用 `token_hash` 精确查找，同时检查 `revoked_at IS NULL AND expires_at > now()`。
2. 命中 `revoked_reason='rotated'` 的记录 → 立即把该 `family_id` 下所有未撤销记录置 `revoked_reason='reuse_detected'`，返回 401 并写审计。
3. 轮转在同一事务内完成：旧记录 `revoked(rotated)` + 插入新记录（同 `family_id`、`parent_id=旧id`）。
4. **不存明文、不存 JWT**。refresh 与 access 是两种凭证，access 不落库。

### 3.5 密码与登录安全

`failed_login_count >= 阈值` → `status='locked'`，并撤销该用户全部 refresh token；解锁需管理员操作并写审计。修改密码、禁用用户同样触发全量撤销（`revoked_reason` 分别为 `password_change` / `user_disabled`）。

### 3.6 V1 预置角色与权限矩阵（`DEC-008` `DEC-009`）

`is_system=true`，由种子数据创建，租户不可改权限。

| 角色 code | 名称 | scope | 职责 | 权限要点 |
|---|---|---|---|---|
| `platform_admin` | Platform Admin | platform | 平台级管理 | 全部权限，含 `user:*` `role:*`、跨租户 `tenant:*` |
| `mssp_admin` | MSSP Admin | tenant | 管理授权范围内的客户与成员 | `tenant:write` `member:write` `device:*` `template:*` `destination:*` `metrics:read` `audit:read` `report:export` |
| `delivery_engineer` | Delivery Engineer | tenant | 设备、模板、接入配置 | `device:*` `ingestion:write` `template:*` `event:read` `metrics:read` |
| `operations_engineer` | Operations Engineer | tenant | 设备监控、异常处理、投递重试 | `device:read` `event:read` `delivery:read` `delivery:retry` `metrics:read` `audit:read` |
| `customer_viewer` | Customer Viewer | tenant | 只读查看所属客户数据与报告 | `device:read` `event:read` `metrics:read` `report:export` |

约束：

- `platform_admin` 只通过 `user_roles` 授予；其余 4 个只通过 `tenant_members.role_id` 授予。
- 同一个用户可在多个租户担任不同角色（多行 `tenant_members`）。
- 角色固定，不做自定义角色与权限表达式（`DEC-008`）；新增功能只能往权限字典加权限码，再调整预置映射。

---

## 4. 租户域

### 4.1 `tenants`

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | |
| code | varchar(32) | NOT NULL UNIQUE | 短标识，用于生成设备/端点编号前缀 |
| name | varchar(128) | NOT NULL | 企业客户名称 |
| contact_name | varchar(64) | NULL | 客户对接人 |
| contact_email | varchar(254) | NULL | |
| status | varchar(16) | NOT NULL, CHECK in (`active`,`disabled`,`archived`), DEFAULT `active` | 停用不删数据 |
| timezone | varchar(64) | NOT NULL DEFAULT `Asia/Shanghai` | **仅用于展示**，存储一律 UTC |
| remark | text | NULL | |
| created_at / updated_at | timestamptz | NOT NULL DEFAULT now() | |
| deleted_at | timestamptz | NULL | 停用优先，清理需授权 + 审计 |

### 4.2 `tenant_members`

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | |
| tenant_id | uuid | NOT NULL FK→tenants | |
| user_id | uuid | NOT NULL FK→users | |
| role_id | uuid | NOT NULL FK→roles | 租户内角色 |
| created_at | timestamptz | NOT NULL DEFAULT now() | |

唯一约束：`UNIQUE(tenant_id, user_id)`。这是「谁能访问哪个租户」的唯一事实来源。

---

## 5. 设备与接入域

### 5.1 `devices`

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | |
| tenant_id | uuid | NOT NULL FK→tenants | |
| name | varchar(128) | NOT NULL | 客户侧设备名，如 `factory-fw-01` |
| device_type | varchar(32) | NOT NULL | `firewall`/`waf`/`linux`/`windows`/`router`/`switch`/`other` |
| vendor | varchar(64) | NULL | |
| product | varchar(64) | NULL | |
| model | varchar(64) | NULL | |
| firmware | varchar(64) | NULL | 固件差异会导致日志格式差异，必须留位 |
| management_ip | inet | NULL | 设备管理地址（展示用） |
| source_ip_allowlist | inet[] | NULL | 允许发送日志的来源 IP；NULL 表示不限制（仅开发环境允许） |
| status | varchar(16) | NOT NULL, CHECK in (`enabled`,`disabled`,`unreachable`), DEFAULT `disabled` | **设备状态，与数据处理状态无关** |
| parser_template_id | uuid | NULL FK→parser_templates | 当前绑定模板 |
| parser_template_version | integer | NULL | 当前绑定版本号（与 template_id 一起指向不可变版本） |
| last_seen_at | timestamptz | NULL | 最近一次收到该设备日志的时间 |
| remark | text | NULL | |
| created_at / updated_at | timestamptz | NOT NULL DEFAULT now() | |
| deleted_at | timestamptz | NULL | 禁用优先于删除 |

唯一约束：`UNIQUE(tenant_id, name)`。
索引：`(tenant_id, status)`。

> `parser_template_id + parser_template_version` 的落地方式见 `OPEN-006`。若改为独立绑定表，本节与 `DATA_MODEL` 索引、`API_SPEC` 的 parser-binding 接口需同步改。

### 5.2 `device_endpoints`

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | |
| tenant_id | uuid | NOT NULL | 冗余列，用于复合 FK 与查询 |
| device_id | uuid | NOT NULL，复合 FK→(devices.id, devices.tenant_id) | |
| protocol | varchar(16) | NOT NULL, CHECK in (`syslog_udp`,`syslog_tcp`,`http`) | |
| listen_port | integer | NULL | 端口型接入使用；`http` 为 NULL |
| path_token | varchar(64) | NULL, UNIQUE | HTTP 接入的唯一路径凭证（不可猜），`/ingest/{path_token}` |
| framing | varchar(16) | NULL | `newline` / `octet-counting`，仅 TCP |
| max_message_bytes | integer | NOT NULL DEFAULT 65536 | 单条上限 |
| status | varchar(16) | NOT NULL, CHECK in (`active`,`paused`), DEFAULT `active` | |
| created_at / updated_at | timestamptz | NOT NULL DEFAULT now() | |

唯一约束：`UNIQUE(protocol, listen_port)`（端口不可复用，见 `OPEN-001` 方案 A/B 差异）、`UNIQUE(device_id, protocol)`。

### 5.3 `ingestion_configs`

接入的业务开关与限流参数（与 endpoint 的传输参数分离：endpoint 决定"怎么收"，这里决定"收多少、收不收"）。

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | |
| tenant_id | uuid | NOT NULL | |
| device_id | uuid | NOT NULL | |
| enabled | boolean | NOT NULL DEFAULT false | 总开关，关闭后 Collector 拒收 |
| rate_limit_per_sec | integer | NULL | NULL 表示不限 |
| batch_size | integer | NULL | 批量落库条数（与 `OPEN-002` 联动） |
| config | jsonb | NOT NULL DEFAULT '{}' | 协议相关扩展参数 |
| created_at / updated_at | timestamptz | NOT NULL DEFAULT now() | |

唯一约束：`UNIQUE(device_id)`（V1 一设备一套接入配置）。

---

## 6. 解析模板域

### 6.1 `parser_templates`（模板主表，身份信息）

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | |
| tenant_id | uuid | NULL | **NULL = 平台级公共模板**（可被所有租户引用）；非 NULL = 租户私有模板 |
| name | varchar(128) | NOT NULL | |
| vendor | varchar(64) | NULL | |
| product | varchar(64) | NULL | |
| device_type | varchar(32) | NULL | |
| parser_type | varchar(16) | NOT NULL, CHECK in (`json`,`kv`,`syslog`) | |
| description | text | NULL | |
| created_by | uuid | FK→users | |
| created_at / updated_at | timestamptz | NOT NULL DEFAULT now() | |

唯一约束：`UNIQUE(tenant_id, name)`（`tenant_id` 为 NULL 时用部分唯一索引 `WHERE tenant_id IS NULL`）。

### 6.2 `parser_template_versions`（不可变版本）

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | |
| template_id | uuid | NOT NULL FK→parser_templates | |
| version | integer | NOT NULL | 从 1 递增 |
| status | varchar(16) | NOT NULL, CHECK in (`draft`,`testing`,`test_failed`,`ready`,`published`,`superseded`) | |
| parser_config | jsonb | NOT NULL | 解析阶段配置（分隔符、正则、KV 规则…） |
| field_mappings | jsonb | NOT NULL | 源字段 → 统一 Schema 路径 + 类型转换 |
| schema_version | varchar(16) | NOT NULL DEFAULT `v1` | 统一事件 Schema 版本 |
| required_fields | text[] | NULL | 必填字段清单，校验用 |
| change_note | text | NULL | 版本变更说明 |
| test_sample | text | NULL | 保存测试用样例（便于复现），需脱敏 |
| test_result | jsonb | NULL | 最近一次测试结果摘要 |
| created_by | uuid | FK→users | |
| created_at | timestamptz | NOT NULL DEFAULT now() | |
| published_at | timestamptz | NULL | 发布后此版本行不可 UPDATE（除 status→superseded） |

唯一约束：`UNIQUE(template_id, version)`。
索引：`(template_id, version DESC)`、`(status)`。

**不可变性由应用层 + 数据库权限双重保证**：发布后的版本记录不允许修改 `parser_config` / `field_mappings`；修改必须插入新版本行。若数据库账号权限允许，可加 `BEFORE UPDATE` trigger 仅允许 `status` 字段变更（V1 可选，见 `OPEN-007`）。

---

## 7. 数据域（大表，需重点设计）

### 7.1 `raw_events`

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | 平台生成，**唯一业务关联键** |
| tenant_id | uuid | NOT NULL | |
| device_id | uuid | NOT NULL | |
| endpoint_id | uuid | NULL | 来自哪个接入端点 |
| source_ip | inet | NULL | 实际来源地址，用于核对与排查 |
| protocol | varchar(16) | NOT NULL | `syslog_udp`/`syslog_tcp`/`http` |
| raw_message | text | NOT NULL | 原始日志正文（**未解析、未改写**，便于追溯与重放） |
| message_bytes | integer | NOT NULL | 原始长度，用于超长统计 |
| status | varchar(16) | NOT NULL, CHECK in (`received`,`raw_persisted`,`processing`,`normalized`,`quarantined`), DEFAULT `raw_persisted` | 见 `ARCHITECTURE.md` 5.1 |
| source_hostname | varchar(128) | NULL | 若日志头提供，解析后回填（可选） |
| received_at | timestamptz | NOT NULL DEFAULT now() | 平台接收时间，**不是事件时间** |
| processed_at | timestamptz | NULL | 处理完成时间 |
| enqueued_at | timestamptz | NULL | 最近一次成功入队时间，补偿扫描依据 |
| attempt_count | smallint | NOT NULL DEFAULT 0 | 处理尝试次数，防无限重试 |
| created_at | timestamptz | NOT NULL DEFAULT now() | |

索引（初版，按 `EXPLAIN ANALYZE` 调整）：
- `idx_raw_events_tenant_time (tenant_id, received_at DESC)`
- `idx_raw_events_device_time (device_id, received_at DESC)`
- `idx_raw_events_status_enqueue (status, enqueued_at) WHERE status IN ('raw_persisted','processing')` ← 补偿扫描专用部分索引
- `idx_raw_events_created_brin (created_at)`（超大数据量时考虑 BRIN，待压测决定）

### 7.2 `normalized_events`

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | `event_id` |
| tenant_id | uuid | NOT NULL | |
| device_id | uuid | NOT NULL | |
| raw_event_id | uuid | NOT NULL FK→raw_events, **UNIQUE** | 一条原始日志至多一条标准事件（幂等基石） |
| schema_version | varchar(16) | NOT NULL | 事件 Schema 版本 |
| parser_template_id | uuid | NOT NULL | 模板身份 |
| parser_template_version | integer | NOT NULL | **固化版本号，不可随模板升级变化** |
| event_category | varchar(32) | NOT NULL | `network`/`authentication`/`endpoint`/`web`/`system`/`other` |
| event_type | varchar(64) | NOT NULL | 如 `firewall`/`waf`/`ssh_login` |
| event_action | varchar(64) | NULL | 如 `deny`/`allow`/`login` |
| src_ip | inet | NULL | 对应 Schema `source.ip` |
| src_port | integer | NULL | |
| dst_ip | inet | NULL | 对应 `destination.ip` |
| dst_port | integer | NULL | |
| observer_name | varchar(128) | NULL | |
| message | text | NULL | 归一化后的可读摘要 |
| event_time | timestamptz | NOT NULL | 对应 `@timestamp`（事件发生时间） |
| event_time_source | varchar(16) | NOT NULL DEFAULT `parsed` | `parsed` / `fallback_received_at` / `device_reported`，**禁止把接收时间当事件时间还不标注** |
| received_at | timestamptz | NOT NULL | 从 raw_events 复制，避免 join |
| event_data | jsonb | NOT NULL DEFAULT '{}' | 未映射的原始字段全部保留在此 |
| processed_at | timestamptz | NOT NULL DEFAULT now() | |
| delivery_status | varchar(16) | NOT NULL, CHECK in (`pending`,`delivered`,`retrying`,`dead_letter`,`not_required`), DEFAULT `pending` | 冗余汇总状态，明细在 `delivery_records` |

索引：
- `idx_norm_events_tenant_time (tenant_id, event_time DESC)`
- `idx_norm_events_device_time (device_id, event_time DESC)`
- `idx_norm_events_delivery_pending (delivery_status, processed_at) WHERE delivery_status IN ('pending','retrying')` ← Dispatcher 扫描专用
- `idx_norm_events_category (tenant_id, event_category, event_time DESC)`

### 7.3 `quarantined_events`

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | |
| tenant_id | uuid | NOT NULL | |
| device_id | uuid | NOT NULL | |
| raw_event_id | uuid | NOT NULL FK→raw_events | |
| parser_template_id | uuid | NULL | 失败时使用的模板 |
| parser_template_version | integer | NULL | |
| stage | varchar(16) | NOT NULL | `parse` / `map` / `validate`，失败在哪一环 |
| error_code | varchar(64) | NOT NULL | 稳定错误码，见 §11 |
| error_message | text | NOT NULL | **脱敏后**的错误描述，不含完整敏感正文 |
| error_detail | jsonb | NULL | 结构化定位信息（字段名、原因、偏移） |
| retryable | boolean | NOT NULL DEFAULT false | 是否属于可恢复错误 |
| resolution_status | varchar(16) | NOT NULL, CHECK in (`open`,`reprocessing`,`resolved`,`ignored`), DEFAULT `open` | |
| failed_at | timestamptz | NOT NULL DEFAULT now() | |
| resolved_at | timestamptz | NULL | |

索引：`(tenant_id, failed_at DESC)`、`(tenant_id, device_id, failed_at DESC)`、`(error_code)`、`(resolution_status) WHERE resolution_status='open'`。

---

## 8. 下游转发域

### 8.1 `output_destinations`

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | |
| tenant_id | uuid | NOT NULL | |
| name | varchar(128) | NOT NULL | |
| type | varchar(16) | NOT NULL, CHECK in (`http`,`syslog_tcp`,`syslog_udp`) | |
| config | jsonb | NOT NULL | 非敏感参数（URL、host、port、格式、超时、重试策略） |
| secret_encrypted | bytea | NULL | 加密后的凭证（token/密钥），**永不进入 API 响应** |
| secret_fingerprint | varchar(64) | NULL | 指纹，用于展示"已配置"而不泄露内容 |
| format | varchar(16) | NOT NULL DEFAULT `json` | `raw` / `json` / `cef` —— 见 `OPEN-005` |
| enabled | boolean | NOT NULL DEFAULT true | |
| timeout_ms | integer | NOT NULL DEFAULT 5000 | |
| max_attempts | smallint | NOT NULL DEFAULT 5 | |
| backoff_base_ms | integer | NOT NULL DEFAULT 1000 | |
| backoff_max_ms | integer | NOT NULL DEFAULT 300000 | |
| created_at / updated_at | timestamptz | NOT NULL DEFAULT now() | |

唯一约束：`UNIQUE(tenant_id, name)`。

### 8.2 `delivery_records`

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | |
| tenant_id | uuid | NOT NULL | |
| event_id | uuid | NOT NULL FK→normalized_events | |
| destination_id | uuid | NOT NULL FK→output_destinations | |
| status | varchar(16) | NOT NULL, CHECK in (`pending`,`delivered`,`retrying`,`dead_letter`), DEFAULT `pending` | 见 `ARCHITECTURE.md` 5.2 |
| attempts | smallint | NOT NULL DEFAULT 0 | 已尝试次数 |
| next_attempt_at | timestamptz | NULL | 退避到何时可再试，Dispatcher 扫描依据 |
| last_error_code | varchar(64) | NULL | |
| last_error_message | text | NULL | 脱敏 |
| last_http_status | integer | NULL | 下游 HTTP 状态码（Syslog 为 NULL） |
| first_attempt_at / delivered_at | timestamptz | NULL | |
| created_at / updated_at | timestamptz | NOT NULL DEFAULT now() | |

唯一约束：`UNIQUE(event_id, destination_id)` ← 保证一个事件对一个目标只有一条投递记录（重试是改 `attempts`，不是插新行）。每次尝试的明细进 `delivery_attempts`。

索引：`idx_delivery_scan (status, next_attempt_at) WHERE status IN ('pending','retrying')`、`(tenant_id, status, created_at DESC)`、`(destination_id, status)`。

### 8.3 `delivery_attempts`（可选但推荐，V1 建议做）

| 字段 | 类型 | 说明 |
|---|---|---|
| id | uuid | PK |
| delivery_id | uuid | FK→delivery_records |
| attempt_no | smallint | 第几次 |
| started_at / finished_at | timestamptz | 耗时统计 |
| result | varchar(16) | `success`/`failed` |
| error_code | varchar(64) | |
| error_message | text | 脱敏 |
| http_status | integer | |
| response_snippet | text | 下游响应摘要，截断 + 脱敏 |

唯一约束：`UNIQUE(delivery_id, attempt_no)`。这张表是"每次尝试时间、错误分类、响应摘要"要求的落点，缺它就只能看到最后一次失败。

---

## 9. 审计与运营域

### 9.1 `audit_logs`

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | |
| actor_id | uuid | NULL FK→users | 系统任务为 NULL |
| actor_username | varchar(64) | NULL | 冗余，用户改名后仍可追溯 |
| tenant_id | uuid | NULL | 平台级操作为 NULL |
| action | varchar(64) | NOT NULL | 如 `device.enable`、`template.publish`、`delivery.retry` |
| resource_type | varchar(32) | NOT NULL | |
| resource_id | uuid | NULL | |
| result | varchar(16) | NOT NULL, CHECK in (`success`,`failure`) | |
| detail | jsonb | NULL | 变更前后摘要（**不含密钥与日志正文**） |
| ip_address | inet | NULL | |
| user_agent | varchar(255) | NULL | |
| created_at | timestamptz | NOT NULL DEFAULT now() | |

索引：`(tenant_id, created_at DESC)`、`(actor_id, created_at DESC)`、`(action, created_at DESC)`。**只追加不更新**。

### 9.2 可选表（V1 视进度决定，实现即登记）

| 表 | 用途 | 触发条件 |
|---|---|---|
| `device_health_snapshots` | 设备在线率 / 接收速率的时间片快照，供看板趋势图 | 阶段 7 若实时聚合性能不足 |
| `report_jobs` | 验收报告异步生成任务 | 阶段 7 若报告生成超过请求超时 |
| `queue_outbox` / `pending_dispatch_tasks` | 若 `OPEN-004` 选择 outbox 方案，替代补偿扫描 | 阶段 5 决策后 |

---

## 10. 关键约束策略

### 10.1 跨租户挂接防护

单列 FK 只能保证"引用存在"，不能保证"同租户"。做法：

```sql
-- 被引用表建立复合唯一键
ALTER TABLE devices ADD CONSTRAINT uq_devices_id_tenant UNIQUE (id, tenant_id);

-- 引用方使用复合外键
ALTER TABLE device_endpoints
  ADD CONSTRAINT fk_device_endpoints_device
  FOREIGN KEY (device_id, tenant_id) REFERENCES devices (id, tenant_id);
```

必须使用复合 FK 的表对：`device_endpoints`、`ingestion_configs`、`raw_events`、`normalized_events`、`delivery_records`（对 `normalized_events` / `output_destinations`）。

### 10.2 唯一约束清单（必须在数据库层）

| 约束 | 表 | 目的 |
|---|---|---|
| `UNIQUE(raw_event_id)` | `normalized_events` | 重复消费不产生重复事件 |
| `UNIQUE(event_id, destination_id)` | `delivery_records` | 投递记录不重复 |
| `UNIQUE(delivery_id, attempt_no)` | `delivery_attempts` | 尝试序号唯一 |
| `UNIQUE(template_id, version)` | `parser_template_versions` | 版本不重复 |
| `UNIQUE(token_hash)` | `refresh_tokens` | 一个 token 只能命中一条记录 |
| `UNIQUE(tenant_id, name)` | `devices` / `output_destinations` | 租户内名称唯一 |
| `UNIQUE(tenant_id, user_id)` | `tenant_members` | 成员关系唯一 |
| `UNIQUE(protocol, listen_port)` | `device_endpoints` | 端口冲突防护 |

### 10.3 删除策略

| 对象 | 策略 |
|---|---|
| 租户 | 停用（`status=disabled`）→ 归档（`archived`）→ 清理需授权 + 审计 + 先备份 |
| 设备 | 禁用，保留历史事件；物理删除仅限"从未产生数据"的误建记录 |
| 模板版本 | 不删除已发布版本（只能 `superseded`）；草稿可删 |
| 事件 / 原始日志 | 按保留策略批量清理，不提供单条删除接口 |
| 用户 | 软删除，保留审计关联 |

---

## 11. 枚举字典（代码与文档共用，改动需三处同步）

| 枚举 | 取值 | 使用位置 |
|---|---|---|
| `raw_event.status` | `received` `raw_persisted` `processing` `normalized` `quarantined` | `raw_events` |
| `delivery.status` | `pending` `delivered` `retrying` `dead_letter` | `delivery_records` |
| `normalized_event.delivery_status` | `pending` `delivered` `retrying` `dead_letter` `not_required` | `normalized_events` |
| `template_version.status` | `draft` `testing` `test_failed` `ready` `published` `superseded` | `parser_template_versions` |
| `protocol` | `syslog_udp` `syslog_tcp` `http` | `device_endpoints` `raw_events` |
| `parser_type` | `json` `kv` `syslog` | `parser_templates` |
| `event_time_source` | `parsed` `device_reported` `fallback_received_at` | `normalized_events` |
| `quarantine.stage` | `parse` `map` `validate` | `quarantined_events` |
| `quarantine.resolution_status` | `open` `reprocessing` `resolved` `ignored` | `quarantined_events` |
| `error_code` | 见下表 | 隔离区、投递记录 |
| `refresh_token.revoked_reason` | `rotated` `logout` `password_change` `user_disabled` `reuse_detected` `admin_revoke` | `refresh_tokens` |
| `role.scope` | `platform` `tenant` | `roles` |
| `role.code` | `platform_admin` `mssp_admin` `delivery_engineer` `operations_engineer` `customer_viewer` | `roles`（`DEC-009`） |

### 错误码（稳定标识，前端按码展示文案）

| 码 | 含义 | retryable |
|---|---|---|
| `PARSE_JSON_INVALID` | JSON 语法错误 | false |
| `PARSE_KV_NO_MATCH` | KV 模式未命中任何字段 | false |
| `PARSE_SYSLOG_MALFORMED` | Syslog 头不符合 RFC | false |
| `MAP_FIELD_TYPE` | 字段类型转换失败 | false |
| `MAP_REQUIRED_MISSING` | 必填字段缺失 | false |
| `SCHEMA_ENUM_INVALID` | 枚举值不在允许集合 | false |
| `TPL_NOT_FOUND` | 绑定模板/版本不存在 | false |
| `TPL_CONFIG_INVALID` | 模板配置本身非法 | false |
| `SYS_DB_UNAVAILABLE` | 数据库不可用 | true |
| `SYS_REDIS_UNAVAILABLE` | Redis 不可用 | true |
| `DELIVERY_TIMEOUT` | 下游超时 | true |
| `DELIVERY_HTTP_5XX` | 下游 5xx | true |
| `DELIVERY_HTTP_4XX` | 下游 4xx（配置/认证问题） | false |
| `DELIVERY_CONN_REFUSED` | 连接被拒 | true |
| `DELIVERY_TLS_ERROR` | TLS 握手失败 | false |
| `DELIVERY_DNS_ERROR` | 域名解析失败 | true |

---

## 12. 保留、分区与备份

| 项 | V1 策略 | 备注 |
|---|---|---|
| `raw_events` 保留 | 默认 30 天（可配置），超期归档或清理 | 客户合规要求可能更长 → 配置项而非硬编码 |
| `normalized_events` 保留 | 默认 90 天 | 同上 |
| `quarantined_events` 保留 | 默认 90 天，`resolved` 后可缩短 | |
| `audit_logs` 保留 | 默认 1 年，不随业务数据清理 | 合规要求 |
| `refresh_tokens` 保留 | 过期后 **7 天** 清理（保留短期用于重放排查），由计划任务删除 | 撤销记录不必永久保留；`reuse_detected` 记录建议同步进审计 |
| 分区 | V1 **不分区**；当单表 > 5000 万行或查询 P95 明显退化时，按月分区 | 需实测数据支撑，见 `DEC-D2` |
| 备份 | 每日 `pg_dump` + WAL 归档（可后续加）；Redis 开 AOF | 恢复演练必须实际执行一次 |
| 数据清理 | 独立脚本 + 审计记录，不通过 API 暴露 | |

---

## 13. 迁移规范（Alembic）

1. 每次结构变更一个迁移脚本，命名 `<rev>_<短描述>.py`。
2. 迁移必须可**前滚**；`downgrade` 尽力提供，涉及数据丢失的操作在注释中写明不可回滚。
3. 不允许在迁移里写业务数据修复逻辑（除必要的默认值回填），数据修复用独立脚本。
4. 迁移文件提交前必须在空库上完整跑一遍 `upgrade head` + `downgrade base`。
5. 本文件每张表的说明必须标注引入/最后变更的迁移版本号。
6. 索引创建对大表使用 `CREATE INDEX CONCURRENTLY`（需在迁移中关闭事务）。

---

## 14. 设计决策与待决事项

### 14.1 已定决策

| ID | 决策 | 代价 / 限制 |
|---|---|---|
| `DEC-D1` | 全库统一 `UUID` 主键（`gen_random_uuid()`），不用自增 bigint | 随机 UUID 在高写入率下索引页分裂更严重；若压测出现明显写放大，切 `uuidv7`（PG 18+）或雪花 ID，届时需迁移 |
| `DEC-D2` | V1 不做时间分区，先单表 + 复合索引 | 大数据量下清理与查询会退化，需在阈值触发后补分区迁移 |
| `DEC-D3` | 状态字段用 `varchar + CHECK`，不用 PG enum | 失去数据库层类型强约束，靠代码与迁移共同保证 |
| `DEC-D4` | `normalized_events` 冗余 `received_at`，不 join `raw_events` | 存两份时间字段，需在写入时保证一致 |
| `DEC-D5` | `delivery_records` 用 `更新 attempts` 而非每次插新行，明细进 `delivery_attempts` | 多一张表；若省略 `delivery_attempts` 则丢失历史尝试记录 |

### 14.2 待决事项

| ID | 问题 | 阻塞阶段 | 备选 |
|---|---|---|---|
| `OPEN-006` | 设备↔模板版本的绑定放在 `devices` 两列，还是独立 `device_parser_bindings` 表（支持绑定历史与生效时间） | 4 | A. devices 冗余两列（简单，无绑定历史）；B. 独立表 + `effective_from`（可审计绑定变更，多一次 join） |
| `OPEN-007` | 是否加 trigger 保证已发布模板版本不可变 | 4 | A. 仅应用层保证（简单，依赖代码纪律）；B. `BEFORE UPDATE` trigger 限制可改字段（强约束，调试稍麻烦） |
| `OPEN-008` | 隔离区是否支持"修正模板后批量重处理" | 7 | A. V1 只读展示（范围小）；B. 支持选中重处理（需 `reprocessing` 状态与幂等保护） |

---

## 变更记录

| 日期 | 版本 | 变更 | 关联迁移 |
|---|---|---|---|
| 2026-12-08 | V1.1 | 新增 `refresh_tokens` 表（哈希存储、轮转家族、重放吊销）；`roles` 增加 `scope` 列；角色改为 5 个预置角色并补权限矩阵（§3.6）；枚举与保留策略同步；`OPEN-003` `OPEN-011` 定稿为 `DEC-006`~`DEC-009` | 无（未实现） |
| 2026-12-08 | V1.0 | 首次建立：18 张核心表字段级设计、复合 FK 防跨租户、索引与枚举字典、5 项决策与 3 项待决 | 无（未实现） |
