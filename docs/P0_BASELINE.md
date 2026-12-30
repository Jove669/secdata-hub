# P0 工程初始化交付说明

> 文档版本：V1.35
> 文档状态：部分实现
> 最后更新：2026-12-30
> 上级索引：[INDEX.md](INDEX.md)
> 对应计划书：[PRODUCT_PLAN.md](PRODUCT_PLAN.md) §5（技术架构）、§6（技术选型）、§9（数据库基线）、§16 阶段 0

本文档是 P0 阶段（`DEVELOPMENT_PLAN.md` P0-01~P0-12）的交付说明：写了什么、为什么这么写、和计划书哪一条对应、哪些已验证、哪些还是假设。

> §0–§5 保留 2026-12-08 的交付背景。2026-12-13 复核发现 P0-04、05、09 尚未完整验收，基础 CI 已由 P0.5 补齐。当前清单见 §6 与 [开发计划](DEVELOPMENT_PLAN.md)。 当前凭证和启动步骤以[快速开始](../README.md#快速开始)为准，构建规则见根目录 [`.dockerignore`](../.dockerignore)。

**本阶段刻意没有实现任何业务功能**：没有登录、没有设备、没有解析、没有转发。`/api/v1` 是空的，数据库没有业务表——这是设计要求，不是遗漏（`backend/tests/unit/test_health.py::test_api_v1_has_no_business_routes_in_p0` 与 `test_config.py::test_no_business_tables_registered_in_p0` 会用测试守住这条线）。

---

## 0. 结论摘要

| 项 | 状态 | 证据 |
|---|---|---|
| Python 包安装（单分发包四进程） | ✅ | `pip install -e ".[dev]"` 成功，`secdata-hub-0.1.0` 可编辑安装 |
| 后端单元测试 | ✅ 14 passed / 3 skipped | `python -m pytest -q`，跳过的是需真实 PG/Redis 的集成用例 |
| 代码规范（ruff lint + format） | ✅ | `ruff check .` = All checks passed；`ruff format --check .` = 56 files |
| 后端服务可启动 + 探针语义正确 | ✅ | `/healthz` 200；`/readyz` 503（无依赖时）；`/api/v1/tenants` 404 |
| Alembic 配置与基线迁移 | ⚠️ 部分 | `alembic history`、`upgrade head --sql` 通过；**对真实 PG 的 upgrade/downgrade 未跑（本机无 Docker）** |
| 三个数据面进程入口 | ✅ | `python -m collector/processor/dispatcher --once` 均退出码 0 |
| 前端构建与类型检查 | ✅ | `npm run build` 成功（1,628 modules，3.23s） |
| Docker Compose 起栈 | ❌ 未验证 | 本机无 docker（`docker: command not found`） |
| 前端开发服务器实际运行 | ⚠️ 未验证 | 只做了 build，未起 dev server 实测代理转发 |

---

## 1. 项目工程初始化

### 1.1 目录结构

```
SecData_Hub/
├── pyproject.toml             # 单分发包：4 个进程 + 依赖 + ruff/pytest 配置
├── alembic.ini                # 纯 ASCII（见 §1.2 的坑）
├── .env.example / .gitignore / .editorconfig
├── backend/                   # 管理 API（模块化单体）
│   ├── app/
│   │   ├── main.py            # create_app()、lifespan、请求 ID 中间件、CORS
│   │   ├── api/health.py      # /healthz /readyz
│   │   ├── api/v1/__init__.py # 空聚合器（P1 起挂载）
│   │   ├── core/              # 共享基础设施：config/logging/db/redis_client
│   │   └── models/base.py     # DeclarativeBase + 命名规范 + 3 个 Mixin（无业务表）
│   ├── migrations/            # Alembic：env.py(异步) + 0001 baseline（空）
│   └── tests/{unit,integration}
├── collector/                 # __main__.py（--once 冒烟）+ common/
├── processor/                 # 同上
├── dispatcher/                # 同上
├── frontend/                  # Vite + Vue3 + TS + Element Plus + Pinia 骨架
├── deploy/                    # docker-compose.yml + Dockerfile.backend + .dockerignore
├── scripts/                   # dev.sh / migrate.sh / seed.py(占位)
└── docs/                      # 文档体系（见 INDEX.md）
```

**与计划书 §5.5 的差异（有意为之）**：计划书列出 `backend/migrations`、`collector/syslog` 等子目录。P0 只创建**当前阶段需要的文件**，`collector/syslog/`、`processor/parsers/` 等目录留到对应阶段再建——空目录会让人误以为已实现。

### 1.2 基础配置

| 文件 | 职责 | 关键决策 |
|---|---|---|
| `pyproject.toml` | 依赖、打包、ruff、pytest 配置的唯一来源 | **单分发包多进程**（`DEC-012`）：一次 `pip install` 后四个进程用不同命令启动，而不是四份依赖声明 |
| `alembic.ini` | 迁移脚本位置、文件命名模板、日志 | **必须纯 ASCII**。Alembic 用系统 locale 编码读 ini，中文 Windows 下默认 GBK，中文注释会直接 `UnicodeDecodeError`（本次实际踩到并修正） |
| `.env.example` | 全量环境变量 + 注释 | 分两段：P0 实际读取的变量 / P1 起才用到的预留变量，避免"配了没生效"的困惑 |
| `.editorconfig` | 缩进、换行、编码 | Python 4 空格 / 其它 2 空格；统一 LF |
| `.gitignore` | 忽略规则 | `.env*` 全部忽略、只放行 `.env.example`；前端 `dist/` 与 `node_modules/` |

**连接串不写进 `alembic.ini`**：`backend/migrations/env.py` 从 `DATABASE_URL` 读取，密码不进版本库。

### 1.3 依赖管理

- **打包形态**：`package-dir` 把 `backend/app` 映射成 `app` 包，`collector`/`processor`/`dispatcher` 各自成包，一次安装。
- **版本策略**：`pyproject.toml` 只写下限（`>=`），实际版本由环境锁定；前端 `package-lock.json` 为唯一事实来源。
- **登记纪律**：任何依赖必须先登进 [DEPENDENCIES.md](DEPENDENCIES.md) 再改依赖文件（`AGENTS.md` §2.1）。本次 P0 引入的依赖已全部登记。
- **P0 未安装**：`pyjwt`、`cryptography`、`python-multipart`（分别属 P1/P6/P7），避免提前引入未验证的包。

### 1.4 环境与运行配置

| 进程 | 启动命令（仓库根目录，已安装后） | 端口 |
|---|---|---|
| backend | `uvicorn app.main:app --reload`（工作目录 `backend/`） | 8000 |
| collector | `python -m collector` | P3 起监听 1514/udp、1514/tcp、8081 |
| processor | `python -m processor` | 无 |
| dispatcher | `python -m dispatcher` | 无 |
| frontend | `cd frontend && npm run dev` | 5173 |
| postgres | compose | 127.0.0.1:5432（仅本机） |
| redis | compose | 127.0.0.1:6379（仅本机） |

环境变量分三组（详见 `.env.example`）：

1. 应用：`APP_ENV` `APP_NAME` `LOG_LEVEL` `LOG_FORMAT`
2. API：`API_HOST` `API_PORT` `CORS_ALLOW_ORIGINS`
3. 依赖：`DATABASE_URL` `DB_POOL_SIZE` `DB_POOL_MAX_OVERFLOW` `DB_ECHO` `REDIS_URL`

配置读取统一走 `app/core/config.py`（Pydantic Settings，`extra="ignore"`）。**四个进程共用同一个 Settings**——`app/core` 是共享基础设施层，不是 "backend 专属"（见 §2.3）。

### 1.5 代码规范

| 范围 | 工具 | 规则 |
|---|---|---|
| Python | **ruff**（lint + format） | `select = E,F,I,UP,B,SIM,ASYNC`；行宽 100；`known-first-party = app/collector/processor/dispatcher` |
| 前端 | **prettier** | 行宽 100、双引号、`trailingComma: all`；`vue-tsc --noEmit` 做类型门禁 |
| 提交前 | 12 月 8 日手动执行，后续 CI 见 §6 | `ruff check . && ruff format --check . && pytest -q && npm run build` |

实际执行结果：`ruff check .` → All checks passed；`ruff format --check .` → 56 files already formatted。过程中修掉了 10 个问题（导入排序、行宽、`pytest.raises(Exception)` 过宽 → 改为 `ValidationError`）。

### 1.6 初始脚本

| 脚本 | 作用 | 备注 |
|---|---|---|
| `scripts/dev.sh` | 请求启用两项依赖，`--with-api` 追加 backend | 早期判断有误报风险。DEC-019 已受控验证，实际环境待验，见 §6 |
| `scripts/migrate.sh` | alembic 封装，统一从仓库根执行 | 缺 `.env` 或 alembic 时明确提示 |
| `scripts/seed.py` | 初始化数据**占位** | 打印 P1-02 计划写入的内容，非 `--dry-run` 时退出码 2，避免"跑了但什么没做"被当成功 |

### 1.7 与计划书阶段 0 的逐项对应

| 计划书要求 | 交付 | 状态 |
|---|---|---|
| Git 仓库和分支约定 | `.gitignore`、`.editorconfig` | ✅ 分支约定见 [CONVENTIONS §4](CONVENTIONS.md#4-分支与提交) |
| 前后端工程初始化 | `backend/app/*`、`frontend/*` | ✅ |
| Docker Compose | `deploy/docker-compose.yml`（postgres/redis/backend + healthcheck + 卷） | 文件完成，**未运行** |
| PostgreSQL、Redis | compose 服务定义（PG 16、Redis 7，仅绑 127.0.0.1） | 同上 |
| 环境变量配置 | `.env.example` + `Settings` | ✅ |
| Alembic | `alembic.ini` + `migrations/env.py` + `0001` 空基线 | ✅ 离线通过，对库未跑 |
| Pytest | `backend/tests/*` + pyproject 配置 + marker 分层 | ✅ 14 passed |
| 基础 CI（可选） | P0.5-06 已实现 | ✅ [GitHub Actions 运行记录](TEST_PLAN.md#83-ci) |

---

## 2. 技术架构细化

### 2.1 系统分层

| 层 | 组成 | 职责 | 禁止 |
|---|---|---|---|
| 入口层 | `api/`（HTTP 路由）、`*/__main__.py`（进程入口） | 参数解析、协议适配、路由 | 写 SQL、写业务判断 |
| 应用层 | `services/`（P1 起） | 业务编排、事务边界、审计 | 依赖 `Request` 对象、直接拼 SQL |
| 领域/数据访问层 | `repositories/`（P1 起）、`models/` | 查询构造、ORM 映射 | 业务分支判断 |
| 基础设施层 | `core/`（config/logging/db/redis_client） | 配置、日志、连接池、探活 | 业务概念 |
| 前端层 | `frontend/src`（views/stores/router/auth） | 展示与交互 | 权限终判、直连数据库 |

### 2.2 核心模块职责

| 模块 | 目录 | P0 状态 | 后续阶段 |
|---|---|---|---|
| Auth / IAM | `backend/app/modules/{auth,iam}` | 未建 | P1 |
| Tenant | `modules/tenant` | 未建 | P1 |
| Device / Ingestion | `modules/{device,ingestion}` | 未建 | P2 |
| Parser Template | `modules/parser_template` | 未建 | P4 |
| Event 查询 | `modules/event` | 未建 | P3–P5 |
| Destination / Delivery | `modules/{destination,delivery}` | 未建 | P6 |
| Metrics / Audit / Report | `modules/{metrics,audit,report}` | 未建 | P1（audit）/ P7 |
| Collector | `collector/` | 入口 + 空 common | P3 |
| Processor | `processor/` | 入口 + 空 common | P4–P5 |
| Dispatcher | `dispatcher/` | 入口 + 空 common | P6 |

> `modules/`、`services/`、`repositories/`、`schemas/` 目前只有 `.gitkeep`：**不预建空模块**，避免"看起来实现了"。

### 2.3 模块边界与依赖关系

```mermaid
flowchart TD
    subgraph API["backend（管理面）"]
        R["api/ 路由"] --> S["services/ 业务编排"] --> RP["repositories/ 数据访问"] --> M["models/ ORM"]
    end
    subgraph DP["数据面进程"]
        C["collector"] 
        P["processor"]
        D["dispatcher"]
    end
    CORE["app/core 共享基础设施<br/>config · logging · db · redis"]
    R -.-> CORE
    S -.-> CORE
    RP -.-> CORE
    C --> CORE
    P --> CORE
    D --> CORE
    M --> PG[("PostgreSQL")]
    CORE --> PG
    CORE --> RD[("Redis")]
    C -.->|P3 起| PG
    P -.->|P5 起| RD
    D -.->|P6 起| PG
```

**依赖规则（P0 已生效，后续阶段必须遵守）**：

1. `core` 可以被四个进程使用；`api/services/repositories` 只能被 `backend` 使用。**数据面不得 import `app.api` / `app.services`**——否则三进程边界名存实亡。
2. 数据面进程之间**不互相调用**，只通过 PG + Redis 耦合（`ARCHITECTURE.md` §2）。
3. `models` 只被 `repositories`/`services` 使用，`api` 不直接拿 ORM 对象出参（走 `schemas`）。
4. 任何跨层"顺手"引用（如 collector 直接读 `device` 表写业务逻辑）都属于边界破坏，需先改文档。

### 2.4 关键接口（P0 实际暴露）

| 接口 | 语义 | 认证 | 已实现 |
|---|---|---|---|
| `GET /healthz` | 进程存活，**不查依赖** | 无 | ✅ |
| `GET /readyz` | 就绪，查 PG + Redis，任一不可用 → 503 + 明细 | 无 | ✅ |
| `GET /docs` `/openapi.json` | 接口文档 | 无 | ✅（`APP_ENV=prod` 时自动关闭） |
| `/api/v1/*` | 业务接口 | — | **空**（P1 起按 `API_SPEC.md` 挂载） |

内部契约：

- 数据库访问只经 `app.core.db`（`init_engine` / `get_session` / `check_database`），业务代码不自己建引擎。
- Redis 访问只经 `app.core.redis_client`，业务代码不散落 `redis` 底层命令（`ARCHITECTURE.md` §6 的同类要求）。
- 日志只经 `app.core.logging.get_logger`，不在业务代码里 `print` 或自建 handler。

### 2.5 数据流（P0 视角）

**请求内**　初版 [请求 ID 中间件](../backend/app/main.py) 直接使用非空 `X-Request-Id` 或生成 UUID，绑定上下文，调用下游并在正常返回时设置响应头。2026-12-20 已按 DEC-018 补验[请求 ID 校验](TEST_PLAN.md#请求编号验证)。2026-12-22 改由 HTTP 入口覆盖整个响应发送过程，已验[独立追踪与中断恢复](TEST_PLAN.md#请求追踪隔离验证)。管理接口[通用 400 和 500](TEST_PLAN.md#管理接口错误验证)已在测试专用路由验证。

**进程启动**：`lifespan` 是唯一初始化点——`configure_logging → init_engine → init_redis → 记录 backend_started`；退出时逆序 `dispose_redis → dispose_engine`。这样保证"引擎未初始化时 `/healthz` 仍 200、`/readyz` 明确 503"，而不是启动即崩。

**日志**　[structlog 配置](../backend/app/core/logging.py)按启动时选定的服务检查操作名，JSON 和控制台仅渲染可信字段。已用合成数据[验证字段过滤](TEST_PLAN.md#日志字段过滤验证)和[独立进程启停](TEST_PLAN.md#独立进程启停验证)。[Uvicorn HTTP 输出](TEST_PLAN.md#http-输出验证)已验，端口与代理另验。

### 2.6 非功能性设计（P0 已落地部分）

| 维度 | P0 落地 | 后续 |
|---|---|---|
| 可靠性 | 探针语义分离（liveness 不依赖外部，readiness 拦流量）；连接池 `pool_pre_ping`；会话异常回滚 | 补偿扫描、幂等、重试（P5/P6） |
| 可观测性 | 四进程启停和 HTTP 日志已验，部署验证见 §6 | 真实依赖与代理验证、Prometheus 指标（P3 起）、Grafana（P7） |
| 安全 | PG/Redis 仅绑 127.0.0.1，生产关闭 `/docs`。连接串可通过环境变量覆盖，`Settings` 仍有开发默认值 | JWT 轮转、CSRF、凭证加密（P1/P6） |
| 可运维性 | compose healthcheck + `depends_on: service_healthy`；`--once` 冒烟；重复启动保护待验证 | 备份恢复、升级文档（P8） |
| 性能 | 异步 IO 全链路（asyncpg + redis.asyncio）；池参数可配 | 压测与调参（P8，需真实数据） |
| 可测试性 | marker 分层（unit/integration/e2e），默认不连真实依赖；配置单例可重置 | Playwright E2E（P1-21） |

---

## 3. 数据库详细设计

> **字段级定义以 [DATA_MODEL.md](DATA_MODEL.md) 为唯一事实来源**。本章只写 P0 需要定下来的结构、迁移与初始化方案，避免两处维护同一张表导致漂移。

### 3.1 设计原则（对齐 `DATA_MODEL.md` §1）

| 项 | 约定 |
|---|---|
| 主键 | `UUID`，`server_default=gen_random_uuid()`（PG 13+ 内置） |
| 时间 | `timestamptz`，应用层写 UTC；`created_at`/`updated_at` 由 DB 默认值与 onupdate 维护 |
| 租户 | 业务表必带 `tenant_id`；跨表引用用**复合外键** `(id, tenant_id)` 防跨租户挂接 |
| 状态 | `varchar + CHECK`，不用 PG enum（便于演进） |
| 命名 | 表复数蛇形；索引 `idx_`、唯一 `uq_`、外键 `fk_`、检查 `ck_`、主键 `pk_` —— 已写进 `Base.metadata.naming_convention`，由数据库自动生成 |
| 软删除 | 配置类表 `deleted_at`；事件类表不做软删除 |

`backend/app/models/base.py` 已提供 `UUIDPrimaryKeyMixin` / `TimestampMixin` / `SoftDeleteMixin`，P1 建表时直接组合，不要再手写一遍 id/created_at。

### 3.2 实体关系总览

[DATA_MODEL §2](DATA_MODEL.md#2-实体关系总览) 的 ER 图涉及 20 个实体，含可选的 `delivery_attempts`。`0001` 空基线未创建业务表。核心链路如下。

```mermaid
erDiagram
    tenants ||--o{ devices : owns
    devices ||--o| normalized_events : produces
    raw_events ||--o| normalized_events : yields
    raw_events ||--o| quarantined_events : quarantined_as
    normalized_events ||--o{ delivery_records : delivered_by
    output_destinations ||--o{ delivery_records : receives
    parser_templates ||--o{ parser_template_versions : versions
    users ||--o{ refresh_tokens : holds
    tenants ||--o{ audit_logs : scoped_to
```

### 3.3 表清单与阶段映射

| 表 | 阶段 | 关键约束 | 说明 |
|---|---|---|---|
| `users` `roles` `permissions` `user_roles` `role_permissions` | P1 | `username`/`code` 唯一 | 5 个预置角色 `is_system=true` |
| `tenants` `tenant_members` | P1 | `code` 唯一；`(tenant_id,user_id)` 唯一 | |
| `refresh_tokens` | P1 | `token_hash` 唯一 | 轮转/重放吊销，`family_id` 整族撤销 |
| `devices` `device_endpoints` `ingestion_configs` | P2 | `(tenant_id,name)`；`(protocol,listen_port)` | 端口不可复用 |
| `parser_templates` `parser_template_versions` | P4 | `(template_id,version)` | 已发布版本不可变 |
| `raw_events` `normalized_events` `quarantined_events` | P3–P5 | `normalized_events.raw_event_id` 唯一 | 幂等基石 |
| `output_destinations` `delivery_records` | P6 | `(event_id,destination_id)` 唯一 | 投递明细进 `delivery_attempts` |
| `delivery_attempts` `audit_logs` | P1/P6 | `(delivery_id,attempt_no)` | 审计只追加 |

### 3.4 索引与约束策略（P0 已固化，建表时照做）

- 唯一约束**必须在数据库层**（应用层判重不算）：`normalized_events(raw_event_id)`、`delivery_records(event_id,destination_id)`、`refresh_tokens(token_hash)`、`parser_template_versions(template_id,version)`。
- 扫表型索引用**部分索引**：`WHERE status IN (...)`，只索引活跃行（补偿扫描、投递扫描）。
- 常用过滤字段必须有独立列，不能只放 JSONB。
- 索引不预建"可能有用"的——按 `EXPLAIN ANALYZE` 加（`DATA_MODEL.md` §9.3 已列出初版方向）。

### 3.5 迁移方案

```
alembic.ini                  # 根目录，script_location=backend/migrations
backend/migrations/env.py    # 异步引擎；URL 来自 DATABASE_URL
backend/migrations/versions/ # 0001_baseline.py（空迁移，仅建版本链）
```

| 规则 | 说明 |
|---|---|
| 一个变更一个迁移 | 命名 `<4位序号>_<slug>.py`，如 `0002_add_users.py` |
| 空库验证 | 提交前必须 `upgrade head` + `downgrade base` 各跑一次（`DATA_MODEL.md` §13） |
| 不写业务数据 | 迁移只做结构；数据修复用独立脚本 |
| 大表索引 | 用 `CREATE INDEX CONCURRENTLY`（需在迁移中关闭事务） |
| P0 现状 | 只有 `0001` 空基线；**业务表一张都没建**（测试守住这条） |

已验证：`alembic history` 显示 `<base> -> 0001 (head)`；`alembic upgrade head --sql` 能生成完整 DDL。
**未验证**：连真实 PostgreSQL 执行 `upgrade`/`downgrade`（本机无 Docker）。

### 3.6 初始化数据方案（P1-02 执行，此处只定方案）

**历史方案**　以下是 P0 设计记录。前三步已由 [DEC-030](ARCHITECTURE.md#112-决策记录已定) 取代。逐行忽略冲突会补回缺失的授权，现按[整套清单](../scripts/README.md#预置权限初始化)核对。第 4 步已由 [DEC-031 的受控管道](../scripts/README.md#首个平台管理员)取代，禁止沿用下文历史环境变量。

顺序与幂等要求：

1. **权限字典**（`permissions`）：`resource:action` 全量插入，`ON CONFLICT (code) DO NOTHING`。
2. **5 个预置角色**（`roles`）：`is_system=true`、`scope` 区分 platform/tenant，同样 `ON CONFLICT (code) DO NOTHING`。
3. **角色→权限映射**（`role_permissions`）：按 `DATA_MODEL.md` §3.6 矩阵插入，冲突忽略。
4. **首个平台管理员**：从 `BOOTSTRAP_ADMIN_USERNAME` / `BOOTSTRAP_ADMIN_PASSWORD` 读取，**仅在用户表为空时创建**；创建后要求首次登录改密；变量用完应从 `.env` 移除。
5. 不创建演示租户/设备——那属于 P8 演示数据。

安全约束：

- 种子脚本必须幂等，重复执行不产生重复行、不覆盖已被修改的角色权限。
- 不在种子数据里写死真实客户信息。
- 若已存在 `platform_admin`，禁止"再建一个默认管理员"（`LAST_ADMIN_PROTECTED` 的反向保护）。

### 3.7 与计划书 §9 的对应

| 计划书条目 | 落地位置 | 差异 |
|---|---|---|
| §9.1 核心表（17 张 + 4 可选） | `DATA_MODEL.md` §3–§9 | 新增 `refresh_tokens`（`DEC-006`）、`roles.scope`、`delivery_attempts` 由可选升为推荐 |
| §9.2 数据库约束 | `DATA_MODEL.md` §10 | 额外要求**复合外键**防跨租户（计划书只说"尽量包含租户归属校验"） |
| §9.3 初始索引方向 | `DATA_MODEL.md` §9.3 + 部分索引 | 增加"补偿扫描/投递扫描"专用部分索引 |

---

## 4. 与总计划书的对应关系（汇总）

| 本文章节 | 计划书章节 | 说明 |
|---|---|---|
| §1 工程初始化 | §5.5 仓库结构、§6 技术选型、§16 阶段 0 | 目录与选型落地；差异见 §1.1 |
| §2 技术架构细化 | §5.1–5.4 架构原则与模块、§7 可靠性、§12 可观测性、§13 安全 | 只落地到"骨架可运行"的粒度，可靠性细节仍在 P3–P6 |
| §3 数据库设计 | §9 数据库设计基线 | 结构/迁移/初始化；字段级以 `DATA_MODEL.md` 为准 |
| 决策 | — | `DEC-012` 记录本次工程化取舍 |

---

## 5. 假设与待确认项

### 5.1 已做假设（如不认可请指出，改动波及面见括号）

| # | 假设 | 理由 | 不成立时的影响 |
|---|---|---|---|
| A1 | **单分发包多进程**：四个进程共用一次 `pip install`，用不同命令启动 | 私有化单机部署，四份依赖声明会漂移 | 若改为四镜像/四包，需改 `pyproject.toml`、`Dockerfile`、`scripts/*`（`DEC-012`） |
| A2 | 包管理器：**Python 用 pyproject + setuptools + pip；前端用 npm** | 环境已具备，无额外工具依赖 | 若换 uv/poetry/pnpm，所有文档命令需同步（`TEST_PLAN` §8、`ADR-002` §4） |
| A3 | 后端端口 **8000**、前端 **5173**、PG **5432**、Redis **6379** | 常规约定，与 `README` 端口表一致 | 需同步 `README` §快速开始、`ARCHITECTURE` §10、compose |
| A4 | `/healthz` 不查依赖、`/readyz` 查 PG+Redis | 进程存活和应用就绪分开验证 | 当前 Compose 用前者检查 backend。单独标为 `unhealthy` 不会触发 `unless-stopped` 自动重启 |
| A5 | P0 的 `/api/v1` **完全为空**，不建占位端点 | 避免假端点被前端依赖 | 若前端需要 mock 契约，另建 mock server（不放后端） |
| A6 | 数据库表 **一张都不建**，只留空基线迁移 | 业务表属于 P1+；提前建会脱离 `DATA_MODEL` 演进 | P1-01 需要一次性建 8 张表 + `refresh_tokens` |
| A7 | 前端全量引入 Element Plus | P0 求快 | 首包 1.07 MB（gzip 352 KB），P7 前应改按需引入 |
| A8 | `alembic.ini` 保持纯 ASCII | 中文 Windows 下 locale=GBK 会崩 | 若改回中文注释，Linux/macOS 正常但 Windows 无法启动迁移 |

### 5.2 首次交付时的待确认项（2026-12-08）

后续进展：Q1 已在 P0.5 落地，Q2 沿用 `DEC-012` 的 pip + setuptools，Q3 的 [npm 锁文件](../frontend/package-lock.json) 已入库。Q4 涉及的真实环境验收仍待执行。 Q4 的本机替代环境不能作为 Compose 启动验收证据。

| # | 待确认 | 影响 | 建议 |
|---|---|---|---|
| Q1 | **P0-12 基础 CI 是否要做** | 目前规范与测试只能手动跑；CI 能把"lint+test+build"固化为门禁 | 建议做，但与 Playwright 的 E2E job 分开（`TEST_PLAN` §8.3） |
| Q2 | **`uv` / `poetry` 是否替代 pip+setuptools** | 依赖解析速度、锁文件格式；影响所有命令与 Dockerfile | 建议保持 pip（零额外工具），除非要严格锁 Python 依赖 |
| Q3 | npm 锁文件是否入库 | 当前 `package-lock.json` 已生成但未提交（仓库尚未 `git init`） | 应提交，否则 CI 与本地不一致 |
| Q4 | 是否需要 `docker compose` 之外的本地 PG 方案 | 本机无 Docker，P0 的"干净环境起栈"未验证 | 二选一：装 Docker，或允许本机装 PG/Redis 做开发 |

### 5.3 与既有待决项的关系

本次复核沿用 [开发计划 §2](DEVELOPMENT_PLAN.md) 的 8 条待决项。`OPEN-001` 涉及 P2 端点配置和 P3 来源识别，`OPEN-010` 涉及 P3 分页，`OPEN-004` 涉及 P5 补偿扫描。

---

## 6. 复核结果与未完成项（2026-12-13）

P0-12 的 PR 和主分支 CI 均已通过，范围见 [TEST_PLAN §8.3](TEST_PLAN.md#83-ci)。2026-12-20 已完成 P0-05 的 [TC-DB-001～010](TEST_PLAN.md#数据库隔离验收) 和[单元与集成分层报告](TEST_PLAN.md#后端分层覆盖率)。2026-12-26 已完成 P0-09 的[日志与异常验证](TEST_PLAN.md#日志与异常安全验收)，含 TC-SEC-001 和 TC-LOG-001～010。下表保留尚缺证据或实现的项目。

**P0.6-07 补验顺序（已预检，排至 P8 开头）**　[第 50 轮](TEST_PLAN.md#第五十轮环境预检)复验 06-A/B/C，首次临时目录待核验。P1～P7 开发与本项分开。P8 先按[分版本验证](TEST_PLAN.md#分版本验证)选定副本，再按[真实环境验收流程](TEST_PLAN.md#真实环境验收流程)执行。逐项附上[运行记录](TEST_PLAN.md#真实环境验收记录模板)，覆盖异常、恢复及清理。旧的离线 SQL、构建或 CI 记录仅保留其原有证明范围。

| 项 | 原因 | 补做方式 |
|---|---|---|
| Docker Compose 起栈及必填变量检查 | 已用真实 Compose 离线检查必填密码和占位值。当前本地引擎不可达，未起栈 | 07 按 [TC-DEV-011~018](TEST_PLAN.md#开发启动验收) 验证镜像构建、必填变量、两种模式、旧卷、冲突、故障恢复与环境差异 |
| P0-04 真实 PG 迁移 | 仅有离线 SQL 记录 | P0.6-07 按 [TC-DB-011~012](TEST_PLAN.md#数据库隔离验收) 核对实际目标，在 C 模式独立空库依次执行 `./scripts/migrate.sh upgrade head`、`./scripts/migrate.sh downgrade base`、再次升级，记录各步版本、失败处理和回收结果 |
| 集成测试 3 条 | 历史运行跳过或排除 | 按 [TC-ENV-001~003](TEST_PLAN.md#环境与代理用例) 核实实际目标、三条测试节点和运行结果，再从独立 HTTP 客户端访问 8000。进程内测试无法证明真实端口可用 |
| 前端开发服务器与代理 | 已验证构建，代理未实测 | 按 [TC-ENV-004~005](TEST_PLAN.md#环境与代理用例) 在 5173 严格绑定端口，对照直连和代理的 P0 404、请求 ID 与后端日志，验证后端不可达及恢复 |
| 部署环境日志复核 | [现有处理器](../backend/app/core/logging.py) 已对现有操作过滤字段，异常原文不进入渲染器。HTTP 请求 ID、独立追踪、500 日志关联、[过滤故障处理](TEST_PLAN.md#过滤失败验证)和[输出失败与标准日志](TEST_PLAN.md#日志输出验证)已通过进程内测试。四进程启停和 [HTTP 输出](TEST_PLAN.md#http-输出验证)已验 | 按 [ADR-007](adr/ADR-007-safe-logging-and-errors.md) 在 07 核对驱动及代理日志 |
| 探针真实故障 | [TC-LOG-006](TEST_PLAN.md#就绪探针单元验证) 已验证未初始化和合成驱动异常下的固定详情、逐项状态与 503 | 07 用真实依赖补验 TC-LOG-011 的故障、超时、输出与恢复 |
| 开发脚本 | [dev.sh](../scripts/dev.sh) 已受控验证预检、[容器健康](TEST_PLAN.md#容器健康验证)和[分阶段启动、时限及就绪](TEST_PLAN.md#分阶段启动验证)及[资源与中断恢复](TEST_PLAN.md#资源与中断验证)，06-C 通过 10/10 | 07 核实真实启动、权限和恢复 |
| 配置与已有卷 | 初始化、应用和迁移配置已分离。模板密码留空，backend 仅接收指定字段。旧配置须拆分，保留原卷 | 07 按[角色分工](adr/ADR-006-test-database-isolation.md#测试库分权)验证实际身份、授权及数据保留 |
| 镜像构建 | 根目录限制构建输入，安装前复制 README 与 LICENSE，已静态核对 | 07 分别验上下文与镜像层，见[构建边界](../deploy/README.md#backend-镜像构建边界) |
| 验收资源回收 | 缺独立环境的资源归属与回收证据 | TC-ENV-006 覆盖正常、失败与中断。复核测试资源无残留、对照数据无变化。归属未明或清理未完成时阻塞验收 |
| Element Plus 按需引入 | 不在 P0 范围 | P7 前处理首包体积 |

---

## 变更记录

| 日期 | 版本 | 变更 |
|---|---|---|
| 2026-12-30 | V1.35 | 标注旧管理员交付方式已经废止。 |
| 2026-12-30 | V1.34 | 标注 §3.6 旧冲突处理方案已由 DEC-030 取代。 |
| 2026-12-27 | V1.33 | 保留 P0-04、P0.6-07 未完成状态和历史证据，明确 P8 补验入口。 |
| 2026-12-27 | V1.32 | 登记首次候选复验与真实 Docker 引擎阻塞，保留迁移及部署待验项。 |
| 2026-12-27 | V1.31 | 同步 06-C 受控完成，保留实际起栈、迁移与恢复缺口。 |
| 2026-12-27 | V1.30 | 更新开发启动受控验收范围及两项余项 |
| 2026-12-27 | V1.29 | 登记容器健康复查与未验启动项 |
| 2026-12-27 | V1.28 | 更新启动预检已验范围及剩余分支 |
| 2026-12-26 | V1.27 | 更新凭证分离、构建输入及启动脚本余项 |
| 2026-12-26 | V1.26 | P0-09 已验，保留部署环境日志复核 |
| 2026-12-24 | V1.25 | 补记 TC-LOG-009，P0-09 仍待实际 HTTP 验证 |
| 2026-12-24 | V1.24 | 补记 TC-LOG-008，独立进程与 Uvicorn 另验 |
| 2026-12-22 | V1.23 | 记录日志和接口详情过滤故障单测，输出不可写另验 |
| 2026-12-22 | V1.22 | 记录管理 API 错误响应的进程内验证范围 |
| 2026-12-22 | V1.21 | 更新 structlog 输出范围，保留独立出口等未结项 |
| 2026-12-22 | V1.20 | 记录 HTTP 追踪隔离验证，P0-09 仍待补日志过滤和错误处理 |
| 2026-12-20 | V1.19 | 请求 ID 校验通过，P0-09 保留追踪和日志保护等未结项 |
| 2026-12-20 | V1.18 | 探针响应完成单元验证，真实依赖故障仍待验证 |
| 2026-12-20 | V1.17 | P0-05 已验收，保留 P0-04、09 和真实服务等未结项 |
| 2026-12-20 | V1.16 | 更新清理与中断实测，保留分层覆盖率验收 |
| 2026-12-19 | V1.15 | 更新并行隔离实测与中断恢复待验项 |
| 2026-12-19 | V1.14 | 更新锁竞争实测和剩余隔离验收项 |
| 2026-12-19 | V1.13 | 登记模式 B 提交对照与待验的锁竞争 |
| 2026-12-19 | V1.12 | 更新 TC-DB-006 实测和模式 B 待验项 |
| 2026-12-19 | V1.11 | 更新 TC-DB-005 实测与剩余验收项 |
| 2026-12-18 | V1.10 | 更新 TC-DB-004 实测与剩余验收项 |
| 2026-12-18 | V1.9 | 更新 TC-DB-003 实测与剩余验收项 |
| 2026-12-18 | V1.8 | TC-DB-002 完成独立实例验证，三条探活与 Compose 待验 |
| 2026-12-18 | V1.7 | P0-05 探活建连前检查通过单测，保留真实库验收缺口 |
| 2026-12-16 | V1.6 | 校正配置占位值，登记初始化身份复用与分权验收缺口 |
| 2026-12-14 | V1.5 | P0.6-07 对齐补验顺序、真实端口与代理对照、回收和记录要求，保留历史证据 |
| 2026-12-14 | V1.4 | P0.6-06-C 补录脚本误报、配置与镜像风险，校正健康状态和自动重启的关系 |
| 2026-12-14 | V1.3 | P0.6-06-B 记录请求追踪、异常格式化与就绪探针差距，原验收证据保留 |
| 2026-12-13 | V1.2 | P0.6-06-A 补充 P0-04、05 的测试验收依据，历史运行状态不变 |
| 2026-12-13 | V1.1 | P0.6-01 区分原交付记录和当前复核，补记 CI 证据及待验收内容。 |
| 2026-12-08 | V1.0 | P0 交付说明首次建立：工程骨架、架构细化、数据库设计与迁移/初始化方案、假设与待确认项、未验证清单 |
