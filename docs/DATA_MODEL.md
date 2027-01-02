# SecData Hub 数据库详细设计

> 文档版本：V1.34
> 文档状态：部分实现
> 最后更新：2027-01-02
> 上级索引：[INDEX.md](INDEX.md)　｜　架构依据：[ARCHITECTURE.md](ARCHITECTURE.md)　｜　实体来源：[PRODUCT_PLAN.md](PRODUCT_PLAN.md) 第 9 章

本文件是数据库的**唯一详细依据**。任何表结构变更（字段、类型、约束、索引、枚举值）都必须：先改本文件 → 再写 Alembic 迁移 → 迁移版本号回填到本文件对应的表说明。

---

## 1. 通用约定

| 项 | 约定 | 理由 |
|---|---|---|
| 数据库 | PostgreSQL 15+ | 需要 JSONB、部分索引、`FOR UPDATE SKIP LOCKED` |
| 命名 | 表名复数蛇形（`raw_events`），字段蛇形（`received_at`），索引 `idx_<表>_<列缩写>`，唯一约束 `uq_<表>_<列>`，外键 `fk_<表>_<列>` | 以 [CONVENTIONS](CONVENTIONS.md) 为准 |
| 主键 | `id UUID PRIMARY KEY DEFAULT gen_random_uuid()` | 全局唯一、可跨实例生成；见 §13 决策 `DEC-D1` |
| 租户 | 租户业务数据带 `tenant_id UUID NOT NULL`，值来自服务端授权上下文。公共模板与平台审计的空值语义分别见 §6、§9 | 复合外键见 §10.1 |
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
    refresh_tokens |o--o| refresh_tokens : rotates_to
    users ||--o{ tenant_members : joins
    tenants ||--o{ tenant_members : contains
    roles ||--o{ tenant_members : role_in

    tenants ||--o{ devices : owns
    devices ||--o{ device_endpoints : exposes
    devices ||--o{ ingestion_configs : configured_by
    parser_templates ||--o{ parser_template_versions : versions
    devices ||--o{ device_parser_bindings : history
    parser_template_versions ||--o{ device_parser_bindings : selected
    device_parser_bindings o|--o{ raw_events : pinned

    tenants ||--o{ raw_events : owns
    devices ||--o{ raw_events : produces
    raw_events ||--o| raw_event_payloads : has_body
    raw_events ||--o| normalized_events : yields
    raw_events ||--o| quarantined_events : quarantined_as

    tenants ||--o{ output_destinations : owns
    normalized_events ||--o{ delivery_records : delivered_by
    output_destinations ||--o{ delivery_records : receives
    delivery_records ||--o{ delivery_attempts : attempts

    tenants |o--o{ audit_logs : scoped_to
    users |o--o{ audit_logs : acts
```

> P2 先建设备，P3 建原始记录，P4 才增加[绑定历史与可空引用](#设备绑定历史)。

---

## 3. 身份与权限域

### 3.1 `users`

引入及最后变更为 [0002](../backend/migrations/versions/0002_users_tenants.py)。用户名与邮箱各由唯一约束建立索引，多个空邮箱允许共存。全局身份通过 §4.2 关联租户。[用户列表实测](TEST_PLAN.md#用户列表验证)统一排除软删除用户，禁用或锁定不等于被移出名册。单一租户只读取编号、用户名和显示名作为展示列，平台总表另含状态。

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | |
| username | varchar(64) | NOT NULL, UNIQUE | 登录名，大小写敏感处理在应用层统一 |
| email | varchar(254) | NULL, UNIQUE | 可选 |
| password_hash | varchar(255) | NOT NULL | 带独立随机盐的 Argon2id 编码结果。初始、重置和本人改密均不存明文，不返回哈希 |
| display_name | varchar(64) | NULL | |
| status | varchar(16) | NOT NULL, CHECK in (`active`,`disabled`,`locked`), DEFAULT `active` | |
| must_change_password | boolean | NOT NULL DEFAULT true | 创建及管理员重置设为 true，只有本人验证旧密码并成功改密才清除 |
| auth_version | bigint | NOT NULL DEFAULT 1，CHECK > 0 | 写入 Access Token 的 `auth_version` 声明。只递增，禁止回退或由客户端指定 |
| locked_at | timestamptz | NULL | 进入 locked 的 UTC 时间，离开 locked 时清空，历史保留在审计表 |
| is_platform_admin | boolean | NOT NULL DEFAULT false | 平台角色的冗余标记。授予与收回时和 `user_roles` 同事务更新，标记与关系不一致时拒绝平台访问 |
| last_login_at | timestamptz | NULL | |
| failed_login_count | smallint | NOT NULL DEFAULT 0，CHECK BETWEEN 0 AND 5 | 连续登录密码错误次数，达到 5 时与锁定状态一起提交 |
| created_at / updated_at | timestamptz | NOT NULL DEFAULT now() | |
| deleted_at | timestamptz | NULL | 软删除，不允许物理删除有审计记录的用户 |

表级 CHECK `ck_users_lock_state` 保证 `locked` 时 `locked_at IS NOT NULL` 且计数为 5，其余状态 `locked_at IS NULL` 且计数小于 5。[登录服务](TEST_PLAN.md#登录凭证与锁定验证)在第五次连续错密时递增认证版本并锁定。§3.4 刷新记录与 §9.1 审计日志已分别由 0006、0007 建表。

### 3.2 `roles` / `permissions`

两表引入及最后变更为 [0003](../backend/migrations/versions/0003_roles_permissions.py)。两张字典表各用 UUID 主键，作用域由 `ck_roles_scope` 限定。角色和权限的对应关系见 §3.3，租户归属见 §4.2。0003 只建结构。§3.6 已独立初始化和核验，运行时内置角色保护待验。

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
| permissions | action | varchar(32) | NOT NULL，V1 使用 `read`、`read_all`、`write`、`create`、`bind`、`test`、`publish`、`retry`、`export` |
| permissions | description | varchar(128) | NULL |

`code` 与 `(resource, action)` 分别唯一。§3.6 每个权限码按冒号分为资源与动作，唯一特例 `event:read:all` 映射为 `(event, read_all)`，与 `(event, read)` 分开。按完整权限码匹配，禁止前缀匹配或通配授权。

### 3.3 `user_roles`（平台级角色） / `role_permissions`

两表引入及最后变更为 [0004](../backend/migrations/versions/0004_role_associations.py)。每行仅含两个非空 UUID，按下表顺序组成联合主键并自动建立唯一索引。四个外键均采用 PostgreSQL 默认的 `NO ACTION`，仍有引用时不能直接删除被引用行。

| 表 | 字段 | 约束 |
|---|---|---|
| user_roles | user_id, role_id | PK(user_id, role_id)，分别引用 users.id、roles.id。业务只允许平台角色 |
| role_permissions | role_id, permission_id | PK(role_id, permission_id)，分别引用 roles.id、permissions.id |

写入前校验 `roles.scope`，普通 ID 外键只能保证角色存在。除下述离线首建外，平台角色授予只接受 `platform_admin`，由具备 `user:write` 的平台管理员操作，保留最后管理员保护。角色权限映射由种子初始化，V1 无编辑接口。[首批授权上下文](TEST_PLAN.md#请求级授权上下文验证)只接受内置角色及正确作用域，读取实际授权并以 §3.6 矩阵为上限，既不补回缺失权限也不接受额外错绑。

**首建例外（DEC-031）**　[仅离线](../scripts/README.md#首个平台管理员)，三张权限表完全匹配且用户、平台绑定和成功首建历史都为空，才可写入首个用户。状态 active、认证版本 1、失败计数 0，设置改密标记和平台标记，同事务插入平台关联和成功审计。已有账号含软删除一律不改。仅唯一同名且仍为上述初始状态、未删除、从未登录、仅有正确绑定和唯一同目标成功记录时重跑返回未变。重跑不核对密码或审计详情。

### 3.4 `refresh_tokens`（`DEC-006` `DEC-007`）

引入及最后变更为 [0006](../backend/migrations/versions/0006_refresh_tokens.py)。[P1-05 普通登录首发](TEST_PLAN.md#刷新凭证首发验证)已在独立库验证。每次普通登录写入新族首行，前后指针与撤销字段为空。签发与到期用同一 UTC 时刻计算，摘要冲突不覆盖、不自动重试。[轮转和重放检测](TEST_PLAN.md#刷新轮转与重放验证)已在独立库验证。清理仍待实现。Refresh Token 是**不透明随机串**，服务端只存 SHA-256 哈希。轮转 + 家族吊销防重放。[来源与双提交](TEST_PLAN.md#请求来源与双提交验证)在刷新记录查询之前完成，CSRF 值不入库。校验失败不得撤族或记重放，退出拒绝另记匿名审计。

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | |
| user_id | uuid | NOT NULL FK→users | |
| token_hash | char(64) | NOT NULL **UNIQUE** | SHA-256 十六进制（token 高熵，无需慢哈希） |
| family_id | uuid | NOT NULL | 同一次登录派生出的 token 链共享；重放时整族吊销 |
| parent_id | uuid | NULL，复合自引用见下 | 被它轮转替换的上一个 token，用于追溯链条 |
| issued_at | timestamptz | NOT NULL DEFAULT now() | |
| expires_at | timestamptz | NOT NULL | 签发 + 7 天 |
| revoked_at | timestamptz | NULL | 非空即无效 |
| revoked_reason | varchar(24) | NULL, CHECK in (`rotated`,`logout`,`password_change`,`user_disabled`,`account_locked`,`reuse_detected`,`admin_revoke`) | 见 §11 |
| replaced_by_id | uuid | NULL，复合自引用见下 | 轮转后指向新 token，便于排查 |
| user_agent | varchar(255) | NULL | 辅助识别异常会话 |
| ip_address | inet | NULL | |
| created_at | timestamptz | NOT NULL DEFAULT now() | |

索引：
- `uq_refresh_tokens_token_hash (token_hash)` —— 校验时唯一命中路径
- `idx_refresh_tokens_family (family_id)` —— 整族吊销
- `idx_refresh_tokens_user_active (user_id, expires_at) WHERE revoked_at IS NULL` —— 改密/禁用时批量撤销
- `idx_refresh_tokens_expiry (expires_at, family_id)` 仅筛候选，整族到期复核见[清理顺序](#清理顺序)
- `UNIQUE(id, user_id, family_id)` 作为两条自引用的目标。分别用 `(parent_id, user_id, family_id)` 和 `(replaced_by_id, user_id, family_id)` 引用，采用 `MATCH SIMPLE ON DELETE NO ACTION`，允许链首、链尾空指针。禁止跨用户或跨族引用，禁止级联与自动置空。0006 以 `uq_refresh_tokens_id_user_id_family_id` 保证目标组合唯一。外键只校验非空引用的归属，不能保证双向指针互逆、无环或每次登录只有一条有效记录。

**规则**：

1. 按 `token_hash` 查找，包括已撤销记录。先识别 `rotated` 重放，其他已撤销或过期值拒绝。仅未撤销、未过期、账户有效且无需改密的记录可轮转。
2. 命中 `revoked_reason='rotated'` 的记录时，在同一事务内将同一 `(user_id, family_id)` 下所有未撤销记录标为已撤销，设置 `revoked_reason='reuse_detected'` 并写重放审计，提交后返回 401。
3. 轮转时先锁用户行，再锁并复核刷新记录。在同一事务内插入同一家族的新记录（`parent_id=旧id`），设置旧记录的 `revoked_at`、`revoked_reason=rotated` 和 `replaced_by_id`。提交前不发新凭证。
4. **不存明文、不存 JWT**。refresh 与 access 是两种凭证，access 不落库。

### 3.5 密码与登录安全

以 [ADR-005](adr/ADR-005-account-lifecycle-and-audit.md) 为准。已存在的 active 账户仅在登录密码验证失败时原子递增计数，普通或受限登录验证成功时清零。第 5 次连续失败转为 `locked` 并写入 `locked_at`。已锁定或禁用账户不再累加。解锁、禁用和启用清零计数并清空锁定时间。重置密码不能代替解锁或启用。[本人改密](TEST_PLAN.md#本人改密验证)不改变登录计数和最后登录时间。成功时同事务替换哈希、执行下表变更并记录 auth.change_password。保留已撤销行的原始原因和轮转指针。

| 已提交的操作 | 版本变化 | 撤销有效 Refresh Token 的原因 | 改密要求 |
|---|---|---|---|
| 本人改密 | +1 | `password_change` | 清除 |
| 管理员重置 | +1 | `password_change` | 设为 true |
| 禁用 | +1 | `user_disabled` | 保留 |
| 第五次失败锁定 | +1 | `account_locked` | 保留 |
| 启用、解锁 | 不变 | 不恢复任何旧记录 | 保留 |
| 普通登出 | 不变 | `logout`，仅当前刷新凭证 | 保留 |

[当前退出](TEST_PLAN.md#登出撤销验证)仅将锁内仍有效的当前记录标记为 logout。退出遇到 rotated 时仍按 §3.4 第 2 条撤销同用户同族余项并留重放和退出两条审计，按 API §2.4 返回幂等结果。无 Cookie 的 Bearer 退出不撤刷新记录。批量撤销只更新 `revoked_at IS NULL` 的行，保留旧轮转链与重放证据。账户更新、撤销和必需审计同事务。受限登录不创建 `refresh_tokens` 行。[访问令牌服务](TEST_PLAN.md#访问令牌验证)按令牌中的用户编号过滤软删除，逐次只读取 status、auth_version 和 must_change_password。访问令牌本身不落表。

### 3.6 V1 预置角色与权限矩阵（`DEC-008`、`DEC-009`、`DEC-014`）

**P1-02 已实测**　[独立脚本](../scripts/README.md#预置权限初始化)在 0007 后核对 5 个角色的编码、名称、范围及内置标记，26 个权限的编码和资源动作，以及 80 对授权。以编码关联，UUID 和可空说明不参与授权比较。三表全空才写，完全匹配不写，任何授权差异均拒绝。详见 [TC-AUTH-033](TEST_PLAN.md#预置权限验证)。单独运行 --roles 不给用户分配角色，首建另见 §3.3。

以下是 P1-02 的种子清单，全部角色 `is_system=true`。同一行列出的每个码分别授权，✓ 表示授予，— 表示拒绝。接口叠加的作用域限制见 [API_SPEC §1.6](API_SPEC.md)。

| 代号 | 角色 code | 名称 | scope |
|---|---|---|---|
| P | `platform_admin` | Platform Admin | platform |
| M | `mssp_admin` | MSSP Admin | tenant |
| D | `delivery_engineer` | Delivery Engineer | tenant |
| O | `operations_engineer` | Operations Engineer | tenant |
| V | `customer_viewer` | Customer Viewer | tenant |

| 权限码 | P | M | D | O | V | 限制 |
|---|---|---|---|---|---|---|
| `user:write` | ✓ | — | — | — | — | 平台用户管理与平台角色授予 |
| `user:read`、`role:read` | ✓ | ✓ | — | — | — | M 只能列出本租户成员、查看租户角色及其权限 |
| `tenant:read`、`device:read`、`metrics:read`、`report:read` | ✓ | ✓ | ✓ | ✓ | ✓ | 授权范围内查看 |
| `tenant:write`、`member:read`、`member:write` | ✓ | ✓ | — | — | — | 创建租户额外要求平台作用域，成员只授租户角色 |
| `device:write`、`ingestion:write` | ✓ | ✓ | ✓ | — | — | 设备和接入配置 |
| `template:read`、`template:write`、`template:test`、`template:publish`、`template:bind` | ✓ | ✓ | ✓ | — | — | 绑定与回滚同时校验读取和绑定权 |
| `destination:read`、`destination:write`、`report:create` | ✓ | ✓ | ✓ | — | — | 下游配置与报告生成 |
| `event:read`、`delivery:read` | ✓ | ✓ | ✓ | ✓ | — | 事件含隔离区。查询资格不授予敏感正文访问权 |
| `event:read:all` | ✓ | — | — | — | — | 显式跨租户事件列表，另需 `event:read` 和平台作用域 |
| `delivery:retry`、`audit:read` | ✓ | ✓ | — | ✓ | — | 平台审计另需平台作用域 |
| `report:export` | ✓ | ✓ | ✓ | — | ✓ | 导出和下载另需 `report:read` |

约束：

- `platform_admin` 只通过 `user_roles` 授予；其余 4 个只通过 `tenant_members.role_id` 授予。
- 同一个用户可在多个租户担任不同角色（多行 `tenant_members`）。
- 角色固定，不做自定义角色与权限表达式（`DEC-008`）；新增功能只能往权限字典加权限码，再调整预置映射。

---

## 4. 租户域

### 4.1 `tenants`

引入及最后变更为 [0002](../backend/migrations/versions/0002_users_tenants.py)。编码由唯一约束建立索引。两表的 `updated_at` 插入时默认取数据库时间，ORM 更新时生成 `now()`，原生 SQL 更新需显式维护。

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

引入及最后变更为 [0005](../backend/migrations/versions/0005_tenant_members.py)。四个外键均采用默认的 `NO ACTION`。成员行记录一次加入，使用独立 UUID 主键。角色范围、操作者授权、历史行保护和审计须由后端实现。

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | |
| tenant_id | uuid | NOT NULL FK→tenants | |
| user_id | uuid | NOT NULL FK→users | |
| role_id | uuid | NOT NULL FK→roles | 写入前校验 `scope=tenant`，禁止授予平台角色 |
| created_at | timestamptz | NOT NULL DEFAULT now() | |
| removed_at | timestamptz | NULL | NULL 表示当前有效，移除时间不得早于加入时间 |
| removed_by | uuid | NULL FK→users | 移除操作人，与移除时间同时填写或同时为空 |

表级检查 `ck_tenant_members_removal_pair` 要求 `(removed_at IS NULL) = (removed_by IS NULL)`，`ck_tenant_members_removal_time` 要求 `removed_at IS NULL OR removed_at >= created_at`。0005 只为有效关系建立下列部分唯一索引，不叠加全表唯一约束。

```sql
CREATE UNIQUE INDEX uq_tenant_members_active
    ON tenant_members (tenant_id, user_id)
    WHERE removed_at IS NULL;
```

[DEC-038](adr/ADR-003-tenant-authorization-context.md#单请求授权依据) 的成员修改上下文先检查调用人，再在同一目标租户内核对子成员 ID。首批写依赖沿用此顺序，角色快照也按同一租户限定。用户列表与总数在同一语句中用 EXISTS 验证当前成员关系。授权、成员列表、计数、角色更新和移除均限定 `removed_at IS NULL` 并核对目标租户。移除后保留原行及角色。重新加入必须创建新 ID 并显式指定租户角色，禁止复用旧行。并发重复加入由索引裁决，唯一冲突返回 409。成员变更与审计同事务，提交后的下一请求按最新关系判定，不影响其他租户。平台权限仍按 §3.3 独立校验。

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
| source_ip_allowlist | inet[] | NULL | 各协议共用，按规范化后的单个主机地址精确匹配。空数组拒绝全部，NULL 仅限明确的本地开发环境放行，其他环境拒绝 |
| status | varchar(16) | NOT NULL, CHECK in (`enabled`,`disabled`,`unreachable`), DEFAULT `disabled` | **设备状态，与数据处理状态无关** |
| last_seen_at | timestamptz | NULL | 最近一次收到该设备日志的时间 |
| remark | text | NULL | |
| created_at / updated_at | timestamptz | NOT NULL DEFAULT now() | |
| deleted_at | timestamptz | NULL | 禁用优先于删除 |

唯一约束：`UNIQUE(tenant_id, name)`。
索引：`(tenant_id, status)`。

> 当前模板通过[设备绑定历史](#设备绑定历史)查询。设备表不重复存版本。

### 5.2 `device_endpoints`

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | |
| tenant_id | uuid | NOT NULL | 冗余列，用于复合 FK 与查询 |
| device_id | uuid | NOT NULL，复合 FK→(devices.id, devices.tenant_id) | |
| protocol | varchar(16) | NOT NULL, CHECK in (`syslog_udp`,`syslog_tcp`,`http`) | |
| listen_port | integer | 按协议 CHECK | Syslog 必填 1–65535，HTTP 必须为 NULL |
| path_token_hash | varchar(64) | NULL, UNIQUE | HTTP 路径凭证文本（UTF-8）的 SHA-256 小写十六进制摘要。原值不落库，约束见下 |
| framing | varchar(16) | 按协议 CHECK | TCP 必填 `newline` 或 `octet-counting`，其他协议必须为 NULL |
| max_message_bytes | integer | NOT NULL, CHECK (> 0) | 创建时显式写入，UDP 默认 8192，TCP 和 HTTP 默认 65536。HTTP 限整个请求体 |
| status | varchar(16) | NOT NULL, CHECK in (`active`,`paused`), DEFAULT `active` | 预留 HTTP 端点须显式写入 `paused`，不得沿用 `active` 默认值 |
| created_at / updated_at | timestamptz | NOT NULL DEFAULT now() | |

#### 端点约束

[DEC-024](ARCHITECTURE.md#414-入站端点归属) 由 P2-01 迁移落实。当前尚无业务表。

- `UNIQUE(protocol, listen_port)` 在所有租户间生效。TCP 与 UDP 可同号。PostgreSQL 普通唯一约束允许多个 HTTP 端口为 NULL，不能使用 `NULLS NOT DISTINCT`。停用或暂停保留原绑定，不因状态改变释放端口。
- `UNIQUE(device_id, protocol)` 限制每台设备每种协议最多一个端点。建立 `UNIQUE(id, device_id, tenant_id)` 供 §10.1 引用。设备与端点的租户必须一致。
- 按协议分别 CHECK 端口和分帧方式。对必填分支显式判断 `IS NOT NULL`，避免 SQL 的未知值通过 CHECK。可用端口集合由部署限定，后端按[创建契约](API_SPEC.md#41-接入端点管理)校验。

按 [ADR-004](adr/ADR-004-sensitive-data-boundary.md) 设计 P2-01 的 CHECK。非 HTTP 端点摘要必须为 NULL。HTTP 端点无摘要时必须为 `paused`，启用前须配置摘要，非空摘要必须符合 `^[0-9a-f]{64}$`。替换只保留新摘要，事务失败保留原值。凭证生成与输入见 API_SPEC §4.1。当前只有空基线迁移，无业务数据迁移。

### 5.3 `ingestion_configs`

接入的业务开关与限流参数（与 endpoint 的传输参数分离：endpoint 决定"怎么收"，这里决定"收多少、收不收"）。

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | |
| tenant_id | uuid | NOT NULL | |
| device_id | uuid | NOT NULL | |
| enabled | boolean | NOT NULL DEFAULT false | 总开关，关闭后 Collector 拒收 |
| rate_limit_per_sec | integer | NULL | NULL 表示不限 |
| batch_size | integer | NULL，CHECK (batch_size BETWEEN 1 AND 100) | Syslog 每端点独立凑批，NULL 采用 100 条，1 表示逐条。HTTP 不读取该值 |
| config | jsonb | NOT NULL DEFAULT '{}' | 协议相关扩展参数 |
| created_at / updated_at | timestamptz | NOT NULL DEFAULT now() | |

唯一约束：`UNIQUE(device_id)`（V1 一设备一套接入配置）。`(device_id, tenant_id)` 复合外键引用 `devices(id, tenant_id)`。

[DEC-025](ARCHITECTURE.md#原始日志批量写入) 在 P2-01 为已有设计列增加范围约束。100 毫秒等待上限及进程容量由 Collector 统一控制，不写入设备配置。P3-06 复用原有表和索引，未新增批次表或本地文件。

---

## 6. 解析模板域

### 6.1 `parser_templates`（模板主表，身份信息）

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | |
| tenant_id | uuid | NULL | NULL 表示平台公共模板，租户有权读取、绑定时可引用，不能修改。私有模板只能在所属租户使用 |
| name | varchar(128) | NOT NULL | |
| vendor | varchar(64) | NULL | |
| product | varchar(64) | NULL | |
| device_type | varchar(32) | NULL | |
| parser_type | varchar(16) | NOT NULL, CHECK in (`json`,`kv`,`syslog`) | |
| description | text | NULL | |
| created_by | uuid | FK→users | |
| created_at / updated_at | timestamptz | NOT NULL DEFAULT now() | |

唯一约束：`UNIQUE(tenant_id, name)`（`tenant_id` 为 NULL 时用部分唯一索引 `WHERE tenant_id IS NULL`）。

`id`、`tenant_id`、`parser_type` 在创建时确定。主表更新触发器拒绝变更这三项，含公共与私有之间的转换。比较可空归属用 `IS DISTINCT FROM`。修改展示信息不改变版本规则。

### 6.2 `parser_template_versions`（不可变版本）

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | |
| template_id | uuid | NOT NULL FK→parser_templates(id) ON DELETE NO ACTION | 不随主表清理级联删除 |
| version | integer | NOT NULL, CHECK > 0 | 从 1 递增，创建时锁模板主行分配 |
| status | varchar(16) | NOT NULL, CHECK in (`draft`,`testing`,`test_failed`,`ready`,`published`,`superseded`) | |
| parser_config | jsonb | NOT NULL | 解析阶段配置（分隔符、正则、KV 规则…） |
| field_mappings | jsonb | NOT NULL | 源字段 → 统一 Schema 路径 + 类型转换 |
| schema_version | varchar(16) | NOT NULL DEFAULT `v1` | 统一事件 Schema 版本 |
| required_fields | text[] | NULL | 必填字段清单，校验用 |
| change_note | text | NULL | 版本变更说明 |
| test_sample | text | NULL | 仅允许单独保存的脱敏样例。试解析请求不写此列，无法确保安全则不保存 |
| test_result | jsonb | NULL | 仅发布校验的固定结果码，不保存样例、配置片段或异常原文。试解析不写此列 |
| created_by | uuid | FK→users | |
| created_at | timestamptz | NOT NULL DEFAULT now() | |
| published_by | uuid | NULL FK→users(id) ON DELETE NO ACTION | 实际发布人，独立于创建人 |
| published_at | timestamptz | NULL | 首次发布的数据库 UTC 时间，后续不可改 |

唯一约束：`UNIQUE(template_id, version)`。
索引：`(template_id, version DESC)`、`(status)`。

#### 模板版本保护

[DEC-028](ARCHITECTURE.md#模板发布事务) · P4-01 由 Alembic 建立以下保护，尚无已执行的迁移版本。

- 部分唯一索引 `UNIQUE (template_id) WHERE status = 'published'` 保证每模板至多一个当前发布版。行级 CHECK 要求 `published` 和 `superseded` 的两个发布字段均非空，其余状态两者均为空。部分唯一索引无法保证始终有当前版，版本替换由发布事务负责。
- 版本表用逐行 `BEFORE INSERT OR UPDATE OR DELETE` 触发器。插入只允许草稿，发布字段及校验结果为空。只允许删除草稿。身份、所属模板、版本号、创建人和创建时间不得改写。禁止把同一行挪到其他模板或复用已发布的版本号。
- 更新按 [§5.4 状态机](ARCHITECTURE.md#54-模板版本dec-028)放行。草稿创建时保存规则，后续修改另存新草稿，禁止原地替换配置或复用旧行 UUID。`draft → testing` 仅改状态，`testing → ready/test_failed` 仅改状态和校验结果，`ready → published` 仅改状态、发布人及发布时间。禁止跳步或将失败版本改回草稿。
- 旧行状态为 `published` 时只放行 `published → superseded`，且除状态外新旧行所有列均须相等。旧行状态为 `superseded` 或 `test_failed` 时拒绝任何更新。排除允许变更的列后，对整行其余属性做 NULL 安全比较，新增列默认受保护。违规抛错中止语句，不静默跳过。禁止只检查 `NEW.status` 或只比较两列配置。
- 运行角色不得是对象所有者、超级用户或可切换至迁移身份。管理面按职责授予必要的 DML 权限，Processor 对模板及版本只读。运行角色不得 `TRUNCATE`、修改对象定义、禁用触发器或替换函数。表、函数和触发器由独立迁移身份管理，函数无需提升调用者权限。数据库不代替服务端授权、校验及审计。
- P4-01 在事务内建表、约束、索引、函数和触发器并核验权限。独立空库降级时先移除原始行引用和绑定，再按依赖顺序撤销触发器、函数、索引和表。禁止为修正线上规则删除版本或临时关闭保护。

### 6.3 `device_parser_bindings`

#### 设备绑定历史

`device_parser_bindings` 由 P4-01 建立。每次切换生成新 ID，回到同一版本也一样。

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | 绑定身份 |
| tenant_id | uuid | NOT NULL | 设备所属租户 |
| device_id | uuid | NOT NULL | 与租户共同引用设备 |
| template_id | uuid | NOT NULL | 私有或公共模板 |
| template_version | integer | NOT NULL, CHECK > 0 | 与模板共同引用版本 |
| effective_from | timestamptz | NOT NULL | 区间起点，包含 |
| effective_to | timestamptz | NULL | 区间终点，不含。空值代表当前绑定 |

- `(device_id, tenant_id)` 引用 `devices(id, tenant_id)`，`(template_id, template_version)` 引用 `parser_template_versions(template_id, version)`。建立 `UNIQUE(id, device_id, tenant_id)` 供原始行引用。外键均用 `ON DELETE NO ACTION`。历史保留，禁止删除被引用的设备或版本。
- 唯一索引 `(tenant_id, device_id) WHERE effective_to IS NULL` 防止多个当前绑定。历史查询索引为 `(tenant_id, device_id, effective_from DESC, id DESC)`。`CHECK (effective_to IS NULL OR effective_to > effective_from)` 检查单行区间。
- 部分唯一索引不能排除历史区间重叠。仅允许[切换事务](ARCHITECTURE.md#设备模板绑定)在设备锁内取数据库当前 UTC 时间，同一时刻关闭旧行并开启新行。时间未超过旧起点则整笔回滚并报冲突。禁止补写过去、预约生效或重开历史行。提交后对外可见，按绑定 ID 追溯，不按日志时间反推。
- P4-01 在 P3 的 `raw_events` 增加 `(parser_binding_id, device_id, tenant_id)` 引用上述三列唯一键，既有未领取行留空。P4-10 和 P5-08 写结果时核对该行的模板与版本，禁止取设备最新值。

---

## 7. 数据域（大表，需重点设计）

### 7.1 `raw_events`

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | 平台生成，**唯一业务关联键** |
| tenant_id | uuid | NOT NULL | |
| device_id | uuid | NOT NULL | |
| endpoint_id | uuid | NULL | 表结构保留可空性。V1 三种在线接入一律写入已验证端点，禁止用 NULL 接纳未识别来源 |
| parser_binding_id | uuid | NULL，P4-01 新增 | T1 留空。T2 首次选定后不可随自动重试变化，已领取且为空表示当时无绑定 |
| source_ip | inet | NULL | 三种在线接入均记录核验后的来源地址，与日志正文中的业务 IP 分开 |
| protocol | varchar(16) | NOT NULL | `syslog_udp`/`syslog_tcp`/`http` |
| payload_purged_at | timestamptz | NULL | 清理正文时同事务登记的实际时间。为空却缺正文须告警，不能判为已清理 |
| message_bytes | integer | NOT NULL | 原始长度，用于超长统计 |
| status | varchar(16) | NOT NULL, CHECK in (`raw_persisted`,`processing`,`normalized`,`quarantined`,`dead_letter`), DEFAULT `raw_persisted` | `received` 仅在内存，见架构 §5.1 |
| source_hostname | varchar(128) | NULL | 若日志头提供，解析后回填（可选） |
| received_at | timestamptz | NOT NULL | Collector 记录的实际接收时间，批量写入也逐条保留，不能默认取落库时间 |
| processed_at | timestamptz | NULL | 当前自动处理流程终结时间，含处理死信 |
| enqueued_at | timestamptz | NULL | 最近已确认并成功回写的入队时间，仅作观测，不能用空值推断未入队 |
| attempt_count | smallint | NOT NULL DEFAULT 0, CHECK ≥ 0 | 本轮成功领取次数，含首次。上限配置不得超过 32767 |
| processing_owner | varchar(128) | NULL | 本次消费者实例标识，进程重启后使用新身份 |
| processing_version | bigint | NOT NULL DEFAULT 0, CHECK ≥ 0 | 每次 T2 成功领取递增，回收和人工恢复均不回退 |
| processing_started_at | timestamptz | NULL | 本次领取开始时间，续租不重置 |
| lease_expires_at | timestamptz | NULL | 到期后旧处理者不能再写入 |
| next_enqueue_at | timestamptz | NULL | 下次补偿时间，T1 写入首次补偿期限 |
| next_attempt_at | timestamptz | NULL | 允许处理的最早时间，T1 写入当前时间 |
| last_error_code | varchar(64) | NULL | 最近一次处理错误的稳定错误码，禁止存原文 |
| last_error_at | timestamptz | NULL | 错误判定时间，与错误码同存同清 |
| created_at | timestamptz | NOT NULL DEFAULT now() | |

#### 处理状态约束

[DEC-020](ARCHITECTURE.md#处理事务与确认) 由 P3-06 建立原始表、约束与索引，P4-10、P5-08 分别增加标准事件与隔离记录约束。尚无业务迁移，实际实施时登记 Alembic 修订。下表各组用显式 `IS NULL` / `IS NOT NULL` 的表级 CHECK 约束。

| 状态 | 处理者、开始时间、到期时间 | 两项调度时间 | 完成时间 | 其他 |
|---|---|---|---|---|
| `raw_persisted` | 全空 | 均非空，补投不得早于可处理时间 | 空 | 初始代次和次数为 0 |
| `processing` | 均非空，处理者非空白，到期晚于开始 | 全空 | 空 | 代次、次数均为正 |
| `normalized` | 全空 | 全空 | 非空 | 成功清空处理错误 |
| `quarantined` | 全空 | 全空 | 非空 | 必有错误码和时间，与对应隔离结果一致 |
| `dead_letter` | 全空 | 全空 | 非空 | 必有错误码和时间，保留最终次数 |

每次成功领取只增加一次代次和次数。非等待状态下代次和次数均须为正。错误码和时间必须同时为空或同时非空。两个时间字段的先后约束仅在相关字段齐备时比较。租约是否过期由持锁事务按数据库当前时间判断，不用依赖时间流逝的 CHECK。
另加 `CHECK (payload_purged_at IS NULL OR status IN ('normalized', 'quarantined', 'dead_letter'))`。有清理标记的记录不能再转回待处理。

索引（初版，按 `EXPLAIN ANALYZE` 调整）：
- `idx_raw_events_tenant_time (tenant_id, received_at DESC, id DESC)`
- `idx_raw_events_device_time (tenant_id, device_id, received_at DESC, id DESC)`
- `idx_raw_events_enqueue_due (next_enqueue_at, id) WHERE status = 'raw_persisted'`，按期补投并复核 `next_attempt_at`
- `idx_raw_events_lease_due (lease_expires_at, id) WHERE status = 'processing'`，到期回收
- `idx_raw_events_dead_letter (tenant_id, processed_at DESC, id) WHERE status = 'dead_letter'`，按租户核验处理死信
- `idx_raw_events_created_brin (created_at)`（超大数据量时考虑 BRIN，待压测决定）
- `idx_raw_events_time (received_at DESC, id DESC)` 用于已授权的跨租户时间窗口。单租户清理按时间与 ID 升序选取时，复用 `idx_raw_events_tenant_time` 反向扫描，不重复规划 `idx_raw_events_retention`。

#### 原始正文与元数据

[DEC-021](ARCHITECTURE.md#数据到期与清理) 将 `raw_message` 移到 `raw_event_payloads`。P3-06 同批建两表，迁移待实施。原始 ID、接收时间、处理状态、字节数和关联键仍在 `raw_events`。标准事件和隔离记录只引用元数据。

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | 正文行标识，不进入消息或管理接口 |
| raw_event_id | uuid | NOT NULL UNIQUE | 同一原始记录最多一份正文 |
| device_id | uuid | NOT NULL | 与原始记录同设备 |
| tenant_id | uuid | NOT NULL | 与原始记录同租户 |
| raw_message | text | NOT NULL | 保存期间只读，不复制到预览缓存、审计或错误字段 |

`(raw_event_id, device_id, tenant_id)` 按 §10.1 引用元数据。外键保证子行有父行，不能保证每个父行都有子行。T1 同事务写入两行和调度信息，任一失败全部回滚。清理前须有且只有一份匹配的正文，清理时锁定父行、删正文、写标记和审计，同一事务提交。标记与实际行矛盾时禁止处理、确认或继续删除，转人工核验。

[批量写入](ARCHITECTURE.md#原始日志批量写入) 时，假设复核后有 N 条，T1 须提交 N 条元数据和 N 条正文。按原始 ID 一一配对，保留每条的 `received_at` 和调度时间。任一行失败整笔回滚，禁止跳过冲突行后报告成功。每条独立通知与补偿，批次没有跨进程身份。

### 7.2 `normalized_events`

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | `event_id` |
| tenant_id | uuid | NOT NULL | |
| device_id | uuid | NOT NULL | |
| raw_event_id | uuid | NOT NULL, UNIQUE，复合 FK 见 §10.1 | 同一原始记录最多一条标准事件 |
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
| event_time_source | varchar(32) | NOT NULL DEFAULT `parsed` | `parsed` / `fallback_received_at` / `device_reported`，**禁止把接收时间当事件时间还不标注** |
| received_at | timestamptz | NOT NULL | 从 raw_events 复制，避免 join |
| event_data | jsonb | NOT NULL DEFAULT '{}' | 未映射的原始字段全部保留在此，管理响应不得直接序列化本列 |
| processed_at | timestamptz | NOT NULL DEFAULT now() | |
| delivery_status | varchar(16) | NOT NULL, CHECK in (`pending`,`delivered`,`retrying`,`dead_letter`,`not_required`), DEFAULT `pending` | 冗余汇总状态，明细在 `delivery_records` |
| routed_at | timestamptz | NULL | 首次路由提交时登记，零目标也填写 |
| destination_count | integer | NULL, CHECK ≥ 0 | 已确定的目标数，未路由时为 NULL |

索引：
- `idx_norm_events_tenant_time (tenant_id, event_time DESC, id DESC)`
- `idx_norm_events_device_time (tenant_id, device_id, event_time DESC, id DESC)`
- `idx_norm_events_time (event_time DESC, id DESC)` 支持已授权的跨租户查询
- `idx_norm_events_unrouted (processed_at, id) WHERE routed_at IS NULL` 仅用于首次路由。后续扫描投递记录，避免遗漏混合状态中的任务
- `idx_norm_events_category (tenant_id, event_category, event_time DESC, id DESC)`

### 7.3 `quarantined_events`

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | |
| tenant_id | uuid | NOT NULL | |
| device_id | uuid | NOT NULL | |
| raw_event_id | uuid | NOT NULL, UNIQUE，复合 FK 见 §10.1 | 同一原始记录最多一条当前隔离结果 |
| parser_template_id | uuid | NULL | 失败时使用的模板 |
| parser_template_version | integer | NULL | |
| stage | varchar(16) | NOT NULL | `parse` / `map` / `validate`，失败在哪一环 |
| error_code | varchar(64) | NOT NULL | 稳定错误码，见 §11 |
| error_message | text | NOT NULL | 从稳定错误码映射固定安全说明，无法分类时用通用说明，不拼接输入或异常 |
| error_detail | jsonb | NULL | 仅允许已登记字段名、原因码和数值偏移。未知输入键、匹配文本、校验器上下文等不保存 |
| retryable | boolean | NOT NULL DEFAULT false, CHECK (retryable = false) | V1 隔离数据不重试 |
| resolution_status | varchar(16) | NOT NULL DEFAULT `open`, CHECK in (`open`,`ignored`) | 待核准处置或已授权放弃恢复 |
| failed_at | timestamptz | NOT NULL DEFAULT now() | |
| resolved_at | timestamptz | NULL | 维护事务执行处置的 UTC 时间，与正文清理标记使用同一时刻 |

索引：`(tenant_id, failed_at DESC, id DESC)`、`(tenant_id, device_id, failed_at DESC, id DESC)`、`(failed_at DESC, id DESC)`、`(error_code)`、`(resolution_status) WHERE resolution_status='open'`。

#### 隔离处置约束

P5-08 建表时约束 `CHECK ((resolution_status = 'open' AND resolved_at IS NULL) OR (resolution_status = 'ignored' AND resolved_at IS NOT NULL))`。T3 插入 `open`，管理端只有读取权。仅 P6-10 的独立维护身份可按[清理顺序](#清理顺序)从 `open` 条件更新至 `ignored`，不得反向更新。行内 CHECK 只能检查字段组合，跨表一致性与单向流转须由权限、锁和事务共同保证。尚未执行迁移。

按 DEC-027，T3 只接受与固定绑定一致的模板 ID 和版本。两列在表中允许 NULL，但隔离写入时任一值缺失或不匹配均拒写并告警。重复通知发现上述异常时不得 ACK。

隔离失败的输入值经 `raw_event_id` 关联，禁止复制到 `error_detail`、拼回原文或构造标准事件。无论正文是否到期，均不允许重处理。

---

## 8. 下游转发域

### 8.1 `output_destinations`

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | |
| tenant_id | uuid | NOT NULL | |
| name | varchar(128) | NOT NULL | |
| type | varchar(16) | NOT NULL, CHECK in (`http`,`syslog_tcp`,`syslog_udp`) | |
| config | jsonb | NOT NULL | URL 或 host、port 等非敏感连接参数，不重复保存独立列里的格式、超时或重试策略 |
| secret_encrypted | bytea | NULL | 加密后的凭证（token/密钥），**永不进入 API 响应** |
| secret_fingerprint | varchar(64) | NULL | 保留的内部字段，不对外暴露。`secretConfigured` 按 `secret_encrypted` 是否已配置派生 |
| format | varchar(16) | NOT NULL DEFAULT `json` | `CHECK (type NOT IN ('syslog_tcp','syslog_udp') OR format = 'json')`，见 DEC-023。HTTP 契约沿用 API_SPEC §7 |
| enabled | boolean | NOT NULL DEFAULT true | |
| version | bigint | NOT NULL DEFAULT 1, CHECK > 0 | 每次有效修改递增，包含启停、地址、凭证和重试策略变更 |
| timeout_ms | integer | NOT NULL DEFAULT 5000 | |
| max_attempts | smallint | NOT NULL DEFAULT 5 | |
| backoff_base_ms | integer | NOT NULL DEFAULT 1000 | |
| backoff_max_ms | integer | NOT NULL DEFAULT 300000 | |
| created_at / updated_at | timestamptz | NOT NULL DEFAULT now() | |

唯一约束：`UNIQUE(tenant_id, name)`。

配置约束为 `timeout_ms > 0`、`1 ≤ max_attempts ≤ 32767`、`0 < backoff_base_ms ≤ backoff_max_ms`。格式、超时和重试策略只以表内独立列为准。API 的 `config.timeoutMs` 映射到 `timeout_ms`。

**Syslog 目标（DEC-023）。** P6-01 在 `output_destinations` 现有列上补充 CHECK，迁移尚未实施。Syslog 的 `secret_encrypted` 与 `secret_fingerprint` 均须为空。`config` 必须是 JSON 对象，只存 `host`、`port`、`max_message_bytes`。三个键必需，缺键或 JSON null 显式拒绝，不能依赖 CHECK 对 SQL NULL 的行为。主机为非空字符串，端口为 1 至 65535 的整数，报文上限为正整数，TCP 不超过 65536，UDP 不超过 1200。后端另验主机语法和授权范围。默认值和写入转换见[接口约定](API_SPEC.md#syslog-目标配置)。

不增加事件列、报文缓存表或额外索引。正文合法清理后仍核对元数据、处理结果与目标的归属。投递尝试的 `http_status`、`response_snippet` 和记录的 `last_http_status` 对 Syslog 为空，绝不存储报文副本。

### 8.2 `delivery_records`

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | |
| tenant_id | uuid | NOT NULL | |
| event_id | uuid | NOT NULL FK→normalized_events | |
| destination_id | uuid | NOT NULL FK→output_destinations | |
| destination_version | bigint | NOT NULL, CHECK > 0 | 本轮核准的目标版本，首次取路由快照，死信人工确认后可更新 |
| version | bigint | NOT NULL DEFAULT 1, CHECK > 0 | 投递记录的并发版本，每次领取、状态或调度变更递增 |
| lease_owner | varchar(128) | NULL | 处理者实例，进程重启须换新身份 |
| lease_expires_at | timestamptz | NULL | 回收边界，锁内用数据库时间判定 |
| status | varchar(16) | NOT NULL, CHECK in (`pending`,`delivered`,`retrying`,`dead_letter`), DEFAULT `pending` | 见 `ARCHITECTURE.md` 5.2 |
| attempts | integer | NOT NULL DEFAULT 0, CHECK ≥ 0 | 累计成功领取数，兼作领取代次和最新尝试序号，永不重置 |
| round_attempts | integer | NOT NULL DEFAULT 0 | 本轮已领取次数，死信获准重启时归零 |
| next_attempt_at | timestamptz | NULL | 首次为投递记录创建时间，退避或人工调度时更新，在途和终态为空 |
| last_error_code | varchar(64) | NULL | |
| last_error_message | text | NULL | 按错误类别生成安全说明，禁止复制 URL、请求头、响应正文或异常 |
| last_http_status | integer | NULL | 下游 HTTP 状态码（Syslog 为 NULL） |
| first_attempt_at / delivered_at | timestamptz | NULL | |
| created_at / updated_at | timestamptz | NOT NULL DEFAULT now() | |

唯一约束：`UNIQUE(event_id, destination_id)` ← 保证一个事件对一个目标只有一条投递记录（重试是改 `attempts`，不是插新行）。每次尝试的明细进 `delivery_attempts`。
P6-01 为 `delivery_records` 增加 `UNIQUE(id, tenant_id)`。尝试明细随投递记录清理，禁止跨租户引用。

索引：

- `idx_delivery_scan (next_attempt_at, id) WHERE status IN ('pending','retrying') AND lease_owner IS NULL` 用于到期领取。
- `idx_delivery_expiry (lease_expires_at, id) WHERE lease_owner IS NOT NULL` 用于独立回收。
- `(tenant_id, created_at DESC, id DESC)`、`(tenant_id, destination_id, created_at DESC, id DESC)` 对应列表降序。投递明细仍用 `(delivery_id, attempt_no)` 唯一键反向扫描。

#### 事件查询索引

[DEC-026](ARCHITECTURE.md#事件列表分页) 的 B-tree 索引将等值条件放在前面，随后是各表的时间列和本表主键。单租户带设备或目标筛选时选对应的联合索引。前三类列表另规划不以租户开头的时间索引，以支持授权后的全局顺序。投递列表只允许单租户。索引不能代替租户校验。

原始日志单租户续页的查询形状如下。首页省略最后一项行值比较，参数 `:take` 为页大小加一。此例没有关键词过滤，完整授权、筛选与关联要求见[架构说明](ARCHITECTURE.md#事件列表分页)。

```sql
SELECT id, received_at
FROM raw_events
WHERE tenant_id = :tenant_id
  AND received_at >= :from_utc AND received_at < :to_utc
  AND (received_at, id) < (:last_time, :last_id)
ORDER BY received_at DESC, id DESC
LIMIT :take
```

标准事件改用 `event_time`，隔离记录用 `failed_at`，投递记录用 `created_at`。排序时间在记录存续期间保持不变，不用可变的更新时间、重试时间或关联表 ID。按 P3-06、P4-10、P5-08、P6-01 分期迁移。对照过滤选择性、排序、读取页数和写入成本验证索引，分区仍待实测后评估。本轮无实际迁移。

### 8.3 `delivery_attempts`（V1 必需）

| 字段 | 类型 | 说明 |
|---|---|---|
| id | uuid | PK |
| delivery_id | uuid | NOT NULL，与非空 `tenant_id` 共同引用 `delivery_records(id, tenant_id)` |
| tenant_id | uuid | NOT NULL，与投递记录一致 |
| attempt_no | integer | NOT NULL，正数，等于领取时的 `attempts` |
| destination_version | bigint | NOT NULL，正数，本次尝试核准的目标版本，不保存凭证副本 |
| started_at / finished_at | timestamptz | 开始时间必填。结束时间仅在途时为空，回收时填判定时间，不声称是下游接收时间 |
| result | varchar(16) | NOT NULL，CHECK 限定 `in_flight`、`success`、`failed`、`unknown` |
| error_code | varchar(64) | |
| error_message | text | 仅保留与错误码对应的安全说明，无安全说明时留空 |
| http_status | integer | |
| response_snippet | text | 仅保存过滤后再截断的安全摘要，无法安全处理则留空 |

唯一约束为 `UNIQUE(delivery_id, attempt_no)`，另建部分唯一索引 `uq_delivery_attempts_in_flight (delivery_id) WHERE result = 'in_flight'`。领取和创建一条明细同事务。正常完成或回收只能关闭匹配的在途明细一次，已结束记录不得覆盖。

#### 投递一致性约束

[DEC-022](ARCHITECTURE.md#投递事务) 由 P4-10 建标准事件路由字段与未路由索引，P6-01 建目标、投递和尝试表及租户复合外键。迁移待实施。仅保存目标 ID、核准版本和各次尝试版本，不复制连接地址或凭证。每行遵守以下 CHECK，涉及 NULL 的条件必须用显式空值判断。

| 范围 | 约束 |
|---|---|
| 标准事件 | 未路由时 `routed_at`、`destination_count` 同空且汇总为 `pending`。已路由时两者都非空，仅零目标为 `not_required` |
| 领取与调度 | 两个租约字段同空或同非空。`pending/retrying` 无租约时仅调度时间非空，有租约时处理者非空白、调度时间为空且本轮次数为正。终态无租约、无调度 |
| 计数与时间 | `0 ≤ round_attempts ≤ attempts`。首次领取才写 `first_attempt_at`，累计次数为零时为空，其余非空。仅 `delivered` 有 `delivered_at`，且有尝试。死信必须有安全错误码 |
| 尝试 | 仅 `in_flight` 的结束时间为空，结束时间不得早于开始时间。`failed/unknown` 必有安全错误码。无响应时不虚构 HTTP 状态或摘要 |

同一父行锁下跨表复核目标数、[汇总优先级](ARCHITECTURE.md#多目标状态汇总)、租约与唯一未结束明细、累计序号及核准目标版本对应的预算。目标版本不符时停止新领取，不用新版本的次数上限追溯修改旧尝试。目标配置失效可在领取前进死信，次数和明细均不增加。领取后即使未完成网络请求也保留明细。重试成功清除投递行的最后错误，失败历史留在尝试表。计数或版本即将溢出时拒绝递增并告警，禁止回绕。

[DEC-018 / ADR-007](adr/ADR-007-safe-logging-and-errors.md) 约束隔离与投递错误字段的内容。安全摘要在保存前过滤，读取时仍按权限与展示规则检查。禁止将 `response_snippet`、`error_detail` 整体复制到运行日志。原始事件的持久化规则不变。

---

## 9. 审计与运营域

### 9.1 `audit_logs`

引入及最后变更为 [0007](../backend/migrations/versions/0007_audit_logs.py)。操作者与租户均为可空外键，默认 `NO ACTION`。依据 §2、§10.3 和 [API_SPEC §1.6](API_SPEC.md)，只记录已核实的身份与范围。审计引用存在期间不能物理删除父行。资源类型多样，`resource_id` 不固定引用某张表。[权限审计](TEST_PLAN.md#权限依赖与审计验证)中，平台用户列表无单一资源，未选租户时 tenant_id 也为空。成员修改仅在同租户有效性查实后填写成员编号，成功时 detail.from 和 detail.to 取实际角色。无权查子成员时不填其编号。

| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| id | uuid | PK | |
| actor_id | uuid | NULL FK→users | 仅已核验的用户身份可填写，未认证尝试、系统任务及离线恢复可为空 |
| actor_username | varchar(64) | NULL | 已核验用户的名称快照，禁止将未经验证的登录输入当作操作人身份 |
| tenant_id | uuid | NULL FK→tenants | 仅填写已核实的单一租户，无单一归属时为 NULL |
| action | varchar(64) | NOT NULL | 如 `device.enable`、`template.publish`、`delivery.retry` |
| resource_type | varchar(32) | NOT NULL | |
| resource_id | uuid | NULL | |
| result | varchar(16) | NOT NULL, CHECK in (`success`,`failure`) | |
| detail | jsonb | NULL | 只允许安全变更摘要，不含密码、令牌、凭证及其摘要、样例、日志正文或请求原始路径 |
| ip_address | inet | NULL | |
| user_agent | varchar(255) | NULL | |
| created_at | timestamptz | NOT NULL DEFAULT now() | |

查询索引：`idx_audit_logs_tenant_time (tenant_id, created_at DESC)`、`idx_audit_logs_actor_time (actor_id, created_at DESC)`、`idx_audit_logs_action_time (action, created_at DESC)`。**应用只追加不更新**，到期维护例外见 §12。
- `idx_audit_logs_retention (created_at, id)` 用于独立到期检查。`uq_audit_logs_purge_batch (resource_id) WHERE action = 'retention.purge' AND result = 'success'` 防止重复登记。该动作成功时用 `ck_audit_logs_purge_batch` 要求批次 ID 非空。失败尝试和其他动作不参与此去重。

`template.publish` 写入前由服务端生成并保留本次 `audit_logs.id`。可核实目标时 `resource_id` 为版本行 UUID，`detail` 仅记必要模板 ID、版本号和安全原因码。提交结果不明按[发布事务](ARCHITECTURE.md#模板发布事务)复核。

审计字段按动作逐项构造，`detail` 禁止保存异常对象、堆栈、SQL 参数或未经校验的输入。`user_agent` 等外部元数据需过滤控制字符与敏感内容，仅在该动作允许缺省时才可留空，刷新重放等必记字段仍遵守 API_SPEC §2.3。[DEC-034](adr/ADR-005-account-lifecycle-and-audit.md#刷新重放审计) 仅保存可信主机 IP 和固定 UA 类别。必需审计要素缺失时按架构 §9.4 处理，禁止回退到运行日志。

P1-15 已验证 [auth.login 写入](TEST_PLAN.md#登录审计写入验证)。成功从用户表读取名称快照，拒绝时不填操作者字段，仅在目标已核实时写资源编号，摘要只含固定原因码。其他动作另行接入。事务回滚后另写失败审计时，不能将已回滚且不存在的租户写入外键。首建记 `user.bootstrap_admin`，系统无 actor 和租户。成功目标为新用户 UUID，摘要只记平台角色。拒绝或确认回滚时目标为空，仅记固定原因。登录失败记 `auth.login` 和 `failure`，达到阈值另记系统操作 `user.lock`，目标为被锁用户，操作者和租户为空，结果为 `success`，原因 `FAILED_LOGIN_LIMIT`。确认业务回滚后的独立登录失败审计只记 `DEPENDENCY_UNAVAILABLE` 原因。解锁记 `user.unlock`，明确区分平台操作和受控恢复。认证失败的目标仅在已确定时写 `resource_id`。`detail` 只存允许的安全原因、角色变更、恢复单与经核验的操作人标识等必要信息。

### 9.2 可选表（V1 视进度决定，实现即登记）

| 表 | 用途 | 触发条件 |
|---|---|---|
| `device_health_snapshots` | 设备在线率 / 接收速率的时间片快照，供看板趋势图 | 阶段 7 若实时聚合性能不足 |
| `report_jobs` | 验收报告异步生成任务 | 阶段 7 若报告生成超过请求超时 |
| `queue_outbox` / `pending_dispatch_tasks` | DEC-020 使用原始表调度与补偿，不引入此类表 | 另有架构决策时再评估 |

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

必须使用复合 FK 的表对：`device_parser_bindings`、`device_endpoints`、`ingestion_configs`、`raw_events`、`raw_event_payloads`、`normalized_events`、`quarantined_events`、`delivery_records`（对 `normalized_events` / `output_destinations`）及 `delivery_attempts`。

- `raw_events(device_id, tenant_id)` 引用设备复合键。提供端点时，`(endpoint_id, device_id, tenant_id)` 引用 `device_endpoints(id, device_id, tenant_id)`，后者须建立对应唯一键。端点为空时设备归属约束仍然生效。复合外键不检查开关、协议或白名单，Collector 在 T1 内复核并填入实际协议。
- `raw_events` 建立 `UNIQUE(id, device_id, tenant_id)`。原始正文、标准事件和隔离记录分别以 `(raw_event_id, device_id, tenant_id)` 引用该键，三个引用列均非空。仅校验租户无法排除同一租户下的设备错配。
- `normalized_events`、`output_destinations` 分别建立 `UNIQUE(id, tenant_id)`。`delivery_records` 以 `(event_id, tenant_id)`、`(destination_id, tenant_id)` 分别引用，清理不删除目标配置。
- 两张结果表各自唯一仍允许同一个 ID 分别出现在两表中。所有结果写入都须先锁定并复核原始行，同一事务检查互斥、写入唯一合法结果并更新终态。结果冲突先回滚，再独立核验，见[架构 §6.2](ARCHITECTURE.md#处理事务与确认)。
- 上述数据链外键均用 `ON DELETE NO ACTION`，先删除子行，再删除父行。投递明细引用键见 §8.3。

设备绑定及回滚时验证模板版本确属该模板，私有模板必须与设备同租户。仅平台公共模板可例外，禁止把查询不到的归属当作 NULL。复合外键只能验证版本存在，服务端按[授权规则](adr/ADR-003-tenant-authorization-context.md)另验可见性和归属。

### 10.2 唯一约束清单（必须在数据库层）

| 约束 | 表 | 目的 |
|---|---|---|
| `UNIQUE(raw_event_id)` | `raw_event_payloads` | 正文最多一份，清理后不重建 |
| `UNIQUE(raw_event_id)` | `normalized_events` | 重复消费不产生重复事件 |
| `UNIQUE(raw_event_id)` | `quarantined_events` | 重复消费不重复隔离 |
| `UNIQUE(event_id, destination_id)` | `delivery_records` | 投递记录不重复 |
| `UNIQUE(delivery_id, attempt_no)` | `delivery_attempts` | 尝试序号唯一 |
| `uq_delivery_attempts_in_flight` 部分唯一索引（§8.3） | `delivery_attempts` | 每条投递最多一条未结束明细 |
| `uq_roles_code`、`uq_permissions_code` | `roles`、`permissions` | 两表各自的编码唯一，0003 |
| `uq_permissions_resource_action` | `permissions` | 同一资源的同一动作只有一个权限码，0003 |
| `UNIQUE(template_id, version)` | `parser_template_versions` | 版本不重复 |
| `UNIQUE(template_id) WHERE status = 'published'` | `parser_template_versions` | 每模板最多一个当前发布版本 |
| `UNIQUE(tenant_id, device_id) WHERE effective_to IS NULL` | `device_parser_bindings` | 每台设备至多一个当前绑定 |
| `UNIQUE(id, user_id, family_id)` | `refresh_tokens` | 同用户同族的复合自引用目标（0006） |
| `UNIQUE(token_hash)` | `refresh_tokens` | 一个 token 只能命中一条记录 |
| `UNIQUE(path_token_hash)` | `device_endpoints` | 非空摘要唯一，一个有效凭证仅对应一个端点 |
| `UNIQUE(tenant_id, name)` | `devices` / `output_destinations` | 租户内名称唯一 |
| `uq_audit_logs_purge_batch` 部分唯一索引（§9.1，0007） | `audit_logs` | 同一批次最多一条清理成功审计 |
| `uq_tenant_members_active` 部分唯一索引（§4.2，0005） | `tenant_members` | 同一租户与用户最多一条有效成员关系，保留历次移除记录 |
| `UNIQUE(protocol, listen_port)` | `device_endpoints` | 同协议的 Syslog 端口全局唯一，含暂停端点 |
| `UNIQUE(device_id, protocol)` | `device_endpoints` | 同设备同协议只登记一次 |

### 10.3 删除策略

| 对象 | 策略 |
|---|---|
| 租户 | 停用（`status=disabled`）→ 归档（`archived`）→ 清理需授权 + 审计 + 先备份 |
| 设备 | 禁用，保留历史事件；物理删除仅限"从未产生数据"的误建记录。释放端口前须确认旧发送方已停发、旧映射和在途连接已清退，无法确认则保留绑定 |
| 模板版本 | 仅草稿可删。发布过的版本与失败记录均保留，回滚只新增绑定 |
| 事件 / 原始日志 | 按保留策略批量清理，不提供单条删除接口 |
| 用户 | 软删除，保留审计关联 |

---

## 11. 枚举字典（代码与文档共用，改动需三处同步）

| 枚举 | 取值 | 使用位置 |
|---|---|---|
| `raw_event.status` | `raw_persisted` `processing` `normalized` `quarantined` `dead_letter` | `raw_events`，处理死信与投递死信分开 |
| `delivery.status` | `pending` `delivered` `retrying` `dead_letter` | `delivery_records` |
| `normalized_event.delivery_status` | `pending` `delivered` `retrying` `dead_letter` `not_required` | `normalized_events` |
| `delivery_attempt.result` | `in_flight` `success` `failed` `unknown` | `delivery_attempts` |
| `template_version.status` | `draft` `testing` `test_failed` `ready` `published` `superseded` | `parser_template_versions`，`testing` 与 `ready` 仅在发布事务内经过 |
| `protocol` | `syslog_udp` `syslog_tcp` `http` | `device_endpoints` `raw_events` |
| `parser_type` | `json` `kv` `syslog` | `parser_templates` |
| `event_time_source` | `parsed` `device_reported` `fallback_received_at` | `normalized_events` |
| `quarantine.stage` | `parse` `map` `validate` | `quarantined_events` |
| `quarantine.resolution_status` | `open` `ignored` | `quarantined_events`，仅表示处置进度，原始状态始终为 `quarantined` |
| `error_code` | 见下表 | 原始记录 `last_error_code`、隔离区、投递记录 |
| `audit_logs.result` | `success` `failure` | `audit_logs`，0007 |
| `user.status` | `active` `disabled` `locked` | `users`，改密标记独立于账户状态 |
| `refresh_token.revoked_reason` | `rotated` `logout` `password_change` `user_disabled` `account_locked` `reuse_detected` `admin_revoke` | `refresh_tokens` |
| `role.scope` | `platform` `tenant`（默认） | `roles`，0003 |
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
| `TPL_NOT_FOUND` | 首次领取确认设备无绑定。已有引用断裂须异常核验 | false |
| `TPL_CONFIG_INVALID` | 模板配置本身非法 | false |
| `SYS_DB_UNAVAILABLE` | 数据库不可用 | true |
| `SYS_REDIS_UNAVAILABLE` | Redis 不可用 | true |
| `PROCESSING_LEASE_EXPIRED` | 处理租约已过期，回收时登记 | true，达到次数上限则停止 |
| `DELIVERY_TIMEOUT` | 下游超时 | true |
| `DELIVERY_HTTP_5XX` | 下游 500、502、503、504 | true |
| `DELIVERY_HTTP_4XX` | 下游 4xx（配置/认证问题） | false |
| `DELIVERY_CONN_REFUSED` | 连接被拒 | true |
| `DELIVERY_TLS_ERROR` | TLS 握手失败 | false |
| `DELIVERY_HTTP_REJECTED` | 其他非成功 HTTP 响应，不跟随重定向 | false |
| `DELIVERY_CONFIG_INVALID` | 目标停用、配置无效或凭证不可用 | false |
| `DELIVERY_VERSION_CHANGED` | 目标配置已换版本，须重新确认 | false |
| `DELIVERY_OUTCOME_UNKNOWN` | 领取到期，无法确认是否送达 | true，次数耗尽则停止 |
| `DELIVERY_SEND_ABORTED` | 已确认尚未发送，剩余租期不足 | true，次数耗尽则停止 |
| `DELIVERY_DNS_ERROR` | 域名解析失败 | true |

#### Syslog 错误分类

沿用 [DEC-022](ARCHITECTURE.md#投递事务) 的领取与次数规则。配置无效或版本不符在领取前停止。领取后失败必须结束相应明细，错误说明仅用固定文字。

| 码 | 含义 | retryable |
|---|---|---|
| `DELIVERY_SYSLOG_ENCODE` | 必填值非法、版本不支持或无法安全编码 | false |
| `DELIVERY_SYSLOG_OVERSIZE` | 完整报文超过目标上限，或系统明确拒绝过长数据报 | false |
| `DELIVERY_SYSLOG_WRITE` | 连接中断、部分写入或其他临时发送错误 | true，受本轮次数限制 |

超时、连接拒绝、域名解析失败和领取结果未知分别复用 `DELIVERY_TIMEOUT`、`DELIVERY_CONN_REFUSED`、`DELIVERY_DNS_ERROR` 和 `DELIVERY_OUTCOME_UNKNOWN`。禁止从本地写入结果推断远端存储结果。

---

## 12. 保留、分区与备份

### 保留期限

[DEC-021](ARCHITECTURE.md#数据到期与清理) 适用于主库。每次用数据库 UTC 时间固定批次截止点，满期即具备候选资格，日按 24 小时计算，年按 UTC 日历年计算。查询按请求时刻判断展示期限。不能按设备上报的事件时间推算到期。

| 项 | V1 策略 | 备注 |
|---|---|---|
| `raw_event_payloads` | `received_at` 起默认 30 天，可配置，保留天数必须为正 | 到期停止展示和搜索正文，受保护任务的正文延期清理。若延长保留，元数据不得提前删除 |
| `raw_events` | `received_at` 起至少 90 天 | 须等正文和所有关联结果均可清理，处理死信另需处置确认 |
| `normalized_events` | `processed_at` 起默认 90 天 | 关联的 `delivery_records` 和 `delivery_attempts` 同批到期，仍在投递或重试则保留 |
| `quarantined_events` | `failed_at` 起默认 90 天 | `open` 须先核准处置。`ignored` 不提前删除，也不从处置日重新计时 |
| `audit_logs` | `created_at` 起默认 1 年 | 独立授权批次，禁止业务清理连带删除。应用仍只追加 |
| `refresh_tokens` | 整族 `MAX(expires_at)` 再加 7 天 | 轮转或撤销不缩短期限，整族保留期间仍先识别 `rotated` 重放 |
| 分区 | V1 **不分区**；当单表 > 5000 万行或查询 P95 明显退化时，按月分区 | 需实测数据支撑，见 `DEC-D2` |
| 备份 | 每日 `pg_dump` + WAL 归档（可后续加）；Redis 开 AOF | 恢复演练必须实际执行一次 |
| 数据清理 | 独立维护脚本，默认只预览，显式授权后执行 | 不新增 API，不由正常消费进程删除 |

### 清理顺序

1. **复核范围。** [维护流程](../scripts/README.md#保留期维护)按授权目标、租户、类别和截止点分批。锁内重查归属、到期条件、关联完整性和保护项。删除与 `retention.purge` 成功审计同事务。将唯一批次 UUID 写入 `resource_id`，只记录类别、截止点、计数和安全原因码。按 §9.1 对成功批次去重，提交响应丢失先在主库查证，禁止盲重放。失败按架构 §9.4 处理。每批限制记录数、锁等待与总耗时，按到期基准与 ID 稳定翻页，跳过项另行复核。
2. **先清正文。** 满期且处于合法终态才可清理。等待、处理中、需正文的重试或恢复一律延期。处理死信和待处置隔离均须明确授权放弃恢复并留证，否则保留并告警。不得从投递状态单独推断是否仍需原文。Syslog 输出无需正文，合法清理不阻塞其重试。正文清理后保留标记与结果，禁止从其他表拼回原文。
   - 隔离核准单限单租户，逐条关联原始 ID、当前 `processing_version` 与维护批次 UUID。先锁原始行再锁隔离行，复核授权、归属、代次、正文到期、正文存在且无清理标记、唯一隔离记录为 `open` 且无标准事件。预览、到期或普通读取权限都不构成批准。仅预览选批时可跳过单条。批次核准后任何一行锁冲突、超时或复核失败均须整批回滚，不得缩小清单复用原批次 UUID。
   - 同一事务删除对应正文、写 `payload_purged_at`、将 `open` 更新为 `ignored` 并填入相同的 `resolved_at`，同批只登记一次 `retention.purge` 成功审计。按批次 UUID 关联受控核准单，审计不复制原文或整份清单。每条条件写入须命中一行。异常或审计失败全批回滚，提交不明先查主库，再核对批次和各行状态。
   - 已处置行不得重复处置。清理标记、正文、处置状态或证据冲突时停止相关清理并告警。删除整条链前复核核准及清理证据，仍须满足各期限、授权与消息维护窗口。
3. **再清关联链。** 元数据、正文和对应结果都满足期限与[安全条件](ARCHITECTURE.md#数据到期与清理)才可最终删除。共用父行锁，按原始行 → 标准或隔离行 → 投递记录 → 尝试明细加锁，同层按 ID 排序。标准分支按尝试明细 → 投递记录 → 标准事件 → 元数据删除。隔离分支按隔离记录 → 元数据删除。已核准处置的处理死信无结果行。若正文尚在，同批先按上一步处理，仅登记一次批次成功审计。整条链及成功审计同事务，计数或状态不符全批回滚。
4. **单独清理刷新链。** 先锁用户，再按 ID 锁定整族，重新读取所有成员，核实单一用户、链完整、无有效成员且最晚到期已满 7 天。单条 `DELETE` 覆盖该用户整个 `family_id`，核对行数，语句结束时双向自引用均已消失。不能逐条删除或拆族分页。超大族超过事务预算则跳过、告警并安排独立受控窗口。持续轮转会延长整族占用。
5. **审计单独到期。** 只允许专门授权的维护身份清理满期且无保全要求的历史审计，同事务追加本批审计。未核销的清理证据继续保留。不得借此删除账户、租户或设备。备份与 WAL 有独立生命周期，主库清理不等于所有副本已擦除。恢复后先隔离并重核到期和清理记录，再开放查询或消费。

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
| `DEC-D6` | [DEC-021](ARCHITECTURE.md#数据到期与清理) 拆分正文，关联链按依赖顺序清理，刷新令牌整族清理 | 增加联表与维护成本，保留期是最早清理时间，保护项需跟踪 |
| `DEC-D7` | [DEC-022](ARCHITECTURE.md#投递事务) 固化目标集合与版本，投递记录和尝试明细分表，明确 DEC-D5 的明细为必需 | 需要跨表事务、在途约束与到期回收，明细随关联链清理 |
| `DEC-D8` | [DEC-027](ARCHITECTURE.md#设备模板绑定) 记录绑定区间及首次处理所选绑定 | 跨行历史连续性依赖锁内操作，已引用行须保留 |
| `DEC-D9` | [DEC-028](#模板版本保护) 用行级触发器、最小权限和部分唯一索引保护发布历史 | 需要验证迁移角色、运行角色、允许的状态变化和失败回滚 |
| `DEC-D10` | [DEC-029](ARCHITECTURE.md#隔离终态与处置) 保留唯一隔离结果，处置状态只允许 `open → ignored` | 依赖独立维护核准、处置时间约束与批次审计 |

### 14.2 待决事项

本节已无待决项。`OPEN-008` 已按 [DEC-029](ARCHITECTURE.md#隔离终态与处置) 定稿。

---

## 变更记录

| 日期 | 版本 | 变更 | 关联迁移 |
|---|---|---|---|
| 2027-01-02 | V1.34 | 核对平台和租户名册投影与有效成员计数。 | 无结构变更 |
| 2027-01-02 | V1.33 | 核对权限依赖中的成员角色和操作审计字段。 | 无结构变更 |
| 2027-01-02 | V1.32 | 核对目标角色、权限矩阵与有效成员的使用条件。 | 无结构变更 |
| 2027-01-01 | V1.31 | 明确双提交值不入库及刷新记录的查询前置条件。 | 无结构变更 |
| 2027-01-01 | V1.30 | 明确登录计数和改密对刷新记录的影响。 | 无结构变更 |
| 2027-01-01 | V1.29 | 核对退出当前凭证和命中已轮转记录的处置范围。 | 无结构变更 |
| 2026-12-31 | V1.28 | 同步刷新记录双向关联与同用户同族撤销的服务验证。 | 无结构变更 |
| 2026-12-31 | V1.27 | 刷新凭证链首写入已验。按 0006 复合外键和同号异用户实测限定整族处置范围。 | 无结构变更 |
| 2026-12-31 | V1.26 | 说明服务如何核对现有账户字段。 | 无结构变更 |
| 2026-12-31 | V1.25 | §3.1 的旧说明与 §3.4、§9.1 冲突。两人独立复核 0006、0007 和 TC-DB-022～025 后确认两表已迁移，补充锁定实测。 | 无结构变更 |
| 2026-12-30 | V1.24 | 登记首建状态、平台关联和系统审计。 | 无结构变更 |
| 2026-12-30 | V1.23 | §3.6 记录预置数据整套核对及实测范围。 | 无结构变更 |
| 2026-12-30 | V1.22 | §9.1 补充登录结果的实际写入字段。 | 无结构变更 |
| 2026-12-29 | V1.21 | P1-01 审计表。§2 关联图未体现可空，§9.1 漏标租户外键。双人评审后按已核实范围对齐两处，防止悬空引用，保留无单一租户的审计 | 0007 |
| 2026-12-29 | V1.20 | P1-01 刷新令牌与双向引用，按 §1 和 CONVENTIONS §3.3 使用完整列名命名摘要唯一约束 | 0006 |
| 2026-12-29 | V1.19 | P1-01 租户成员关系、移除信息和有效成员部分唯一索引 | 0005 |
| 2026-12-28 | V1.18 | P1-01 增加两张关联表、联合主键和四个外键。§1 原按目标命名，与 CONVENTIONS 和 ORM 不一致，已确认按本表列名统一 | 0004 |
| 2026-12-28 | V1.17 | P1-01 增加角色与权限字典、角色作用域及组合唯一约束 | 0003 |
| 2026-12-28 | V1.16 | P1-01 用户与租户的字段、时间类型、唯一及状态约束落地 | 0002 |
| 2026-12-16 | V1.15 | DEC-029 收敛隔离处置状态、时间与清理约束 | 无（P5-08、P6-10 待实施） |
| 2026-12-16 | V1.14 | DEC-028 登记发布者、部分唯一索引、触发器与权限 | 无（P4-01 待实施） |
| 2026-12-16 | V1.13 | DEC-027 拆出绑定历史与原始行引用 | 无（P4-01 待实施） |
| 2026-12-15 | V1.12 | DEC-026 统一查询排序、复合索引与清理扫描 | 无（P3 至 P6 待实施） |
| 2026-12-15 | V1.11 | DEC-025 限定批量条数与 T1 成对提交 | 无（P2-01、P3-06 待实施） |
| 2026-12-14 | V1.10 | DEC-024 明确端点唯一性、协议约束、白名单和在线写入要求 | 无（P2-01、P3-06 待实施） |
| 2026-12-14 | V1.9 | DEC-023 明确 Syslog 目标约束、安全输出错误码与正文独立性 | 无（P6-01 待实施） |
| 2026-12-14 | V1.8 | DEC-022 增加路由标记、目标版本、租约与必需的尝试明细 | 无（P4-10、P6-01 待实施） |
| 2026-12-14 | V1.7 | DEC-021 拆分正文和元数据，补齐租户外键、刷新自引用、保留期限与清理顺序 | 无（仅设计） |
| 2026-12-14 | V1.6 | DEC-020 补充调度、租约、代次、死信、结果唯一及租户归属约束。时间来源字段扩至 32 字符 | 无（P3-06、P4-10、P5-08 设计） |
| 2026-12-14 | V1.5 | DEC-018 细化隔离、投递和审计字段允许保存的内容 | 无（表、约束、索引不变） |
| 2026-12-13 | V1.4 | DEC-016 补充改密标记、认证版本、锁定、撤销原因、有效成员索引及审计迁移顺序 | 无（P1-01 设计） |
| 2026-12-13 | V1.3 | DEC-015 统一 Argon2id，HTTP 端点改用摘要设计，明确日志、样例和凭证展示边界 | 无（P1、P2 等阶段实现） |
| 2026-12-13 | V1.2 | DEC-014 明确角色作用域、权限字典、成员变更与模板引用限制 | 无（P1 设计） |
| 2026-12-08 | V1.1 | 新增 `refresh_tokens` 表（哈希存储、轮转家族、重放吊销）；`roles` 增加 `scope` 列；角色改为 5 个预置角色并补权限矩阵（§3.6）；枚举与保留策略同步；`OPEN-003` `OPEN-011` 定稿为 `DEC-006`~`DEC-009` | 无（未实现） |
| 2026-12-08 | V1.0 | 首次建立：18 张核心表字段级设计、复合 FK 防跨租户、索引与枚举字典、5 项决策与 3 项待决 | 无（未实现） |
