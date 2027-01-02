# SecData Hub

> 文档版本：V1.46
> 文档状态：部分实现
> 最后更新：2027-01-02
> 上级索引：[文档地图](docs/INDEX.md)

跟项目学习时，从[学习地图](docs/learning-notes/README.md#每轮怎么学)打开本轮导读。

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)](pyproject.toml)
[![Node](https://img.shields.io/badge/node-%3E%3D20-brightgreen)](frontend/package.json)
[![Status](https://img.shields.io/badge/status-alpha-orange)](CHANGELOG.md)
[![CI](https://github.com/Jove669/secdata-hub/actions/workflows/ci.yml/badge.svg)](https://github.com/Jove669/secdata-hub/actions/workflows/ci.yml)

面向 MSSP 场景的私有化、多租户安全日志接入与标准化平台。统一接入不同企业客户的安全设备日志，完成解析、标准化、质量监控，并向客户现有 SIEM / SOC 转发。

> **English**: A multi-tenant security-log ingestion and normalization platform built as a **portfolio project** — demonstrating engineering process (requirement breakdown, module boundaries, reliability, testing, documentation) rather than commercial readiness. Asynchronous FastAPI + PostgreSQL + Redis Streams, four cooperating processes, single-machine Docker Compose deployment.

> **P1-01 已完成 9/9 张表。** [用户与租户](docs/TEST_PLAN.md#用户与租户迁移验证)、[角色与权限](docs/TEST_PLAN.md#角色与权限迁移验证)、[角色关联](docs/TEST_PLAN.md#角色关联迁移验证)、[租户成员](docs/TEST_PLAN.md#租户成员迁移验证)、[刷新令牌](docs/TEST_PLAN.md#刷新令牌迁移验证)、[审计日志](docs/TEST_PLAN.md#审计日志迁移验证)已在独立 PostgreSQL 16 验证。[登录审计写入](docs/TEST_PLAN.md#登录审计写入验证)已用两条连接验证，登录接口待开发。[预置权限](scripts/README.md#预置权限初始化)与[首个管理员初始化](scripts/README.md#首个平台管理员)已在一次性库验证，未操作部署库。[登录服务](docs/TEST_PLAN.md#登录凭证与锁定验证)已验证密码核验、并发锁定与撤销，尚无可登录的页面或端点。[访问令牌签验](docs/TEST_PLAN.md#访问令牌验证)已在服务层实测。[普通登录刷新凭证首发](docs/TEST_PLAN.md#刷新凭证首发验证)已查库验证。[轮转与重放处置](docs/TEST_PLAN.md#刷新轮转与重放验证)已在服务层验证，尚无 Cookie 或 CSRF 联调。[退出当前登录](docs/TEST_PLAN.md#登出撤销验证)已用独立库验证，普通退出后原访问令牌最多仍可用 15 分钟。[本人改密](docs/TEST_PLAN.md#本人改密验证)已验证提交后所有旧会话失效。[来源与 CSRF 校验](docs/TEST_PLAN.md#请求来源与双提交验证)已接到刷新和退出的请求适配器，正式路由待接。[请求级授权上下文](docs/TEST_PLAN.md#请求级授权上下文验证)已验证首批用户和租户场景，[权限依赖和跨租户审计](docs/TEST_PLAN.md#权限依赖与审计验证)已通过进程内请求与真实库验证，[用户列表](docs/TEST_PLAN.md#用户列表验证)已在进程内挂载并查真实库，默认应用尚未装配。[下一步是创建用户](docs/DEVELOPMENT_PLAN.md#下一轮开发交接)。完整部署与平台验收安排在 P8 开头。
> 已交付后端探针、异步 DB/Redis 基础设施、Alembic 空基线、前端骨架和三个数据面进程入口。已核实 [PR 与主分支基础 CI 均通过](docs/TEST_PLAN.md#83-ci)。
> [测试库隔离](docs/TEST_PLAN.md#数据库隔离验收)已部分实现，独立 PostgreSQL 实例已验证分权、回滚和跨连接提交。现有应用日志已通过[字段筛选](docs/TEST_PLAN.md#日志字段过滤验证)和[输入边界](docs/TEST_PLAN.md#日志输入边界验证)单测。[四个进程的启停与配置故障](docs/TEST_PLAN.md#独立进程启停验证)和 [Uvicorn HTTP 日志](docs/TEST_PLAN.md#http-输出验证)已验，代理日志待验。启动脚本已受控验证容器健康和 API 就绪判断，真实启动待验，见[快速开始](#快速开始)。
> [P0 真实环境验收](docs/TEST_PLAN.md#真实环境验收流程)已完成设计。Compose 起栈、P0 历史基线迁移、三条联合探活、实际 HTTP 端口、Vite 代理与故障恢复均待实测。
> 当前进度以 [docs/DEVELOPMENT_PLAN.md](docs/DEVELOPMENT_PLAN.md) §1 为准，P0 细节见 [docs/P0_BASELINE.md](docs/P0_BASELINE.md)。

---

## 这是什么产品

SecData Hub 不是 SIEM，也不替代客户现有分析平台。它位于**日志源**和**下游分析平台**之间，是一个带租户隔离的「数据接入中间层」，专门解决 MSSP 在多客户环境下的重复劳动：

| 痛点 | 本产品的解法 |
|---|---|
| 每接一个新客户都要重配一遍采集链路 | 设备 / 接入 / 模板的登记与复用 |
| 同类设备在不同客户环境日志格式不同 | 解析模板 + 客户级覆盖 + 版本不可变 |
| 解析规则改了，无法回溯历史事件用的哪版规则 | 每条标准事件绑定模板版本 |
| 断连、格式变更、解析失败、投递失败混在一起看不清 | 三类状态分开建模，分别可查可重试 |
| 无法向客户交付接入质量证明 | 租户级质量指标 + 接入验收报告 |

**V1 不做**：SIEM/SOC/XDR 全功能、告警研判与自动响应、DPI/PCAP 抓包、威胁情报平台、Kafka/K8s/微服务、AI 自动解析作为核心依赖。

---

## 技术栈

| 层次 | 选型 |
|---|---|
| 前端 | Vue 3 + TypeScript + Element Plus + Pinia + Vite |
| 管理 API | FastAPI + Pydantic 2 + SQLAlchemy 2 + Alembic |
| 数据接入 | Python asyncio（Syslog UDP/TCP、HTTP Webhook） |
| 存储 | PostgreSQL（配置 / 原始日志 / 标准事件 / 审计） |
| 消息流 | Redis Streams（Consumer Group + ACK + Pending 恢复） |
| 部署 | Docker Compose + Nginx |
| 可观测性 | Prometheus + Grafana + structlog |
| 测试 | Pytest（后端单元/集成）· Vitest（前端纯逻辑）· **Playwright + Chromium**（前端 E2E，多标签并发验收） |

选型不是建议而是基线。替换任一组件都必须先在文档中记录决策，不允许在提交里悄悄替换；新增依赖先登进 [docs/DEPENDENCIES.md](docs/DEPENDENCIES.md) 再改依赖文件。

---

## 仓库结构

```
secdata-hub/
├── README.md                  # 人类入口：这是什么、怎么跑
├── LICENSE                    # MIT
├── CONTRIBUTING.md            # 贡献流程、门禁、会被拒的 PR
├── SECURITY.md                # 漏洞范围与私下报告方式
├── CODE_OF_CONDUCT.md         # 行为准则
├── CHANGELOG.md               # 版本变更（Keep a Changelog）
├── AGENTS.md                  # AI 编码工具入口：规则、约束、文档同步义务
├── pyproject.toml             # 单分发包：四进程依赖 + ruff/pytest 配置
├── alembic.ini                # 迁移配置（纯 ASCII，URL 来自环境变量）
├── .env.example               # 应用配置模板，初始化模板见 deploy/.env.example
├── .github/
│   ├── workflows/ci.yml       # 后端矩阵 + 前端三检查
│   ├── ISSUE_TEMPLATE/        # Bug / Feature 模板
│   └── pull_request_template.md
├── docs/
│   ├── INDEX.md               # 文档地图、阅读顺序、同步矩阵
│   ├── PROJECT_CHARTER.md     # 项目定位、能力矩阵、优先级、简历素材规则
│   ├── CONVENTIONS.md         # 目录与命名约定（文件/代码/DB/API/分支/提交）
│   ├── OPEN_SOURCE_BASELINE.md# 门面建设方案与落地状态
│   ├── PRODUCT_PLAN.md        # 需求基线（做什么、为什么）
│   ├── ARCHITECTURE.md        # 技术架构（进程拓扑、链路、可靠性）
│   ├── DATA_MODEL.md          # 数据库详细设计
│   ├── API_SPEC.md            # API 接口规范
│   ├── DEVELOPMENT_PLAN.md    # 阶段任务拆解与进度
│   ├── TEST_PLAN.md           # 测试策略、用例、演练剧本
│   ├── DEPENDENCIES.md        # 依赖清单（唯一登记处）
│   ├── P0_BASELINE.md         # P0 工程初始化交付说明
│   ├── adr/                   # ADR-001 会话协调、ADR-002 浏览器测试
│   │   ├── ADR-003-tenant-authorization-context.md  # 租户选择与授权
│   │   ├── ADR-004-sensitive-data-boundary.md     # 凭证与敏感数据保护
│   │   ├── ADR-005-account-lifecycle-and-audit.md # 账户生命周期与审计事务
│   │   ├── ADR-006-test-database-isolation.md     # 测试库隔离
│   │   ├── ADR-007-safe-logging-and-errors.md     # 日志与异常保护
│   │   ├── ADR-008-development-startup.md         # 开发启动与恢复
│   │   ├── ADR-009-event-pagination.md            # 事件列表分页
│   │   ├── ADR-010-device-parser-bindings.md     # 设备模板绑定与首次领取
│   │   ├── ADR-011-published-template-immutability.md  # 已发布模板版本保护
│   │   └── ADR-012-quarantine-disposition.md      # 隔离终态与授权处置
│   └── learning-notes/        # 读 README.md 找本轮问题，根目录编号文件为设计专题
│       ├── p0-6/              # 测试、API、日志、开发启动和部署预检
│       ├── p1/                # 认证、租户与权限，从用户和租户建表开始
│       │   ├── 002-roles-permissions.md  # 角色与权限字典、关联表
│       │   ├── 003-refresh-tokens.md     # 登录与刷新记录
│       │   └── 004-audit-logs.md         # 审计记录与清理批次
│       └── 009-postgresql-indexes-and-partitioning.md  # 复合索引与游标
├── backend/                   # 管理 API（模块化单体）
│   ├── app/{main.py,api,core,models}
│   ├── migrations/            # Alembic（0001 空基线，0002 用户与租户，0003 角色与权限，0004 角色关联，0005 租户成员，0006 刷新令牌，0007 审计日志）
│   └── tests/{unit,integration}
├── collector/                 # 接入进程（P0 仅入口）
├── processor/                 # 处理进程（P0 仅入口）
├── dispatcher/                # 转发进程（P0 仅入口）
├── frontend/                  # Vite + Vue3 + TS + Element Plus + Pinia
├── deploy/                    # docker-compose、Dockerfile、prometheus、grafana
├── scripts/                   # dev.sh / migrate.sh / seed.py / check.sh
└── sample-data/               # 演示日志样本与生成器（P3 填充）
```

---

## 快速开始

### 0. 前置

- Python ≥ 3.11（本次在 3.13 上验证）
- Node ≥ 20（本次在 22 上验证）
- 本地编码和单元测试可先按第 2 节进行。首批模型的在线迁移与约束测试使用核准的独立 PostgreSQL，不要求先启动整套 Compose。真实服务启动步骤供需要联调时使用。
- 依赖服务需要 Docker 与支持 `docker compose` 的 Compose 插件。下列示例从仓库根目录执行，使用 Bash。Windows 推荐 WSL2，原生 PowerShell 见[脚本说明](scripts/README.md#跨平台入口)。
- 只在独立开发环境操作。确认 Docker 上下文、已有同名资源和端口属于本工作区。当前 Compose 使用固定容器名，多个副本可能互相冲突。首次起栈未实测，任何一步失败都应停止并按[部署说明](deploy/README.md#开发环境故障恢复)核对。

```bash
git clone https://github.com/Jove669/secdata-hub.git
cd secdata-hub
```

### 1. 配置

认证来源单独使用 `ALLOWED_ORIGINS`。本地模板为 `http://localhost:5173`。已有环境文件需按实际页面来源填写，多个来源用逗号分隔，不带路径、末尾斜杠或默认端口。生产仅允许 HTTPS。缺省拒绝 Cookie 认证，勿借用 CORS 白名单。见[部署说明](deploy/README.md)。

```bash
test -f .env || cp .env.example .env
test -f .env.postgres || cp deploy/.env.example .env.postgres
```

根目录的 [`.env` 模板](.env.example)只给应用使用。填写 `APP_DB_USER`、`APP_DB_PASSWORD` 和 `APP_DB_NAME`。[`.env.postgres` 模板](deploy/.env.example)中的初始化账号和密码只交给 PostgreSQL。两份密码都要填写，使用不同的强随机值。推荐只使用字母、数字、短横线和下划线生成长随机值，避免环境文件插值。不要在终端导出这些变量。

**旧配置须先拆分。** 保留原文件的受保护备份，核对旧卷的实际初始化角色、库名和已有权限。原 `POSTGRES_USER` 和 `POSTGRES_PASSWORD` 迁到 `.env.postgres`，原 `POSTGRES_DB` 对应 `APP_DB_NAME`。将旧应用文件里的初始化项和 `DATABASE_URL` 移出，另配低权限应用身份。旧卷不会自动改密。缺角色、目标不明或无法核实旧凭证时停止，保留数据，见[凭证交付](deploy/README.md#测试环境的凭证交付)。

### 2. 后端

```bash
python -m pip install -e ".[dev]"     # 安装四个进程共用的分发包
python -m pytest -q -m unit           # 仅运行单元测试
```

### 3. 依赖服务（需要 Docker）

```bash
./scripts/dev.sh
```

先确认使用授权的本地 Docker 和独立工作区。脚本在子进程里自动设置 `SDH_WORKSPACE`，用当前目录的摘要给容器、网络和卷加标签。不要自行填写、导出该变量或直接运行 Compose 启动命令。旧卷无标记、换目录或端口冲突时返回 8，按[故障恢复](deploy/README.md#开发环境故障恢复)核对，禁止删卷重试。

返回 0 表示两项各有一个目标容器且均在运行、健康值为 `healthy`。中断返回 130，先确认后台操作已结束，再用原命令重试。只核对状态可运行 `docker container ls --all --filter label=com.docker.compose.project=secdata-hub --format '{{.Names}} {{.Status}}'`。这条命令不能证明归属或应用就绪。

先核对[新卷与旧卷的准备步骤](deploy/README.md#测试环境的凭证交付)。初始化只会准备初始身份与库，应用和迁移角色需另行准备和核验。开发启动不会自动建角色、改密或迁移。在线迁移前仅向独立进程注入 `MIGRATION_DATABASE_URL`，不得写进两份配置或直接粘贴在命令行。以下为 Bash 的一次性隐藏输入示例，未验证目标时不要执行。

```bash
(
  read -r -s -p '输入已核验的迁移连接串 ' MIGRATION_DATABASE_URL || exit 1
  export MIGRATION_DATABASE_URL
  ./scripts/migrate.sh upgrade head
)
```

三条集成探活须单独核实隔离环境，按[后端测试说明](docs/TEST_PLAN.md#81-后端pytest)提供登记文件和本次运行清单。只设置 `SECDATA_INTEGRATION=1` 会在建连前报错。

### 4. 宿主机启动（与第 5 节二选一）

```bash
# 终端一，从仓库根目录启动 API
python -m uvicorn app.main:app --reload

# 另一终端，从仓库根目录执行数据面冒烟（P0 无监听循环）
python -m collector --once
python -m processor --once
python -m dispatcher --once

# 单独终端，从仓库根目录启动前端 → http://localhost:5173
cd frontend && npm install && npm run dev
```

### 5. 容器启动 backend（可选，待整改）

确认依赖、角色和卷归属后才使用 `./scripts/dev.sh --with-api`。脚本已受控验证[参数与工具](docs/TEST_PLAN.md#启动预检验证)和[凭证预检](docs/TEST_PLAN.md#开发凭证验证)，以及[容器健康复查](docs/TEST_PLAN.md#容器健康验证)。[分阶段启动](docs/TEST_PLAN.md#分阶段启动验证)先等待依赖健康，再按需构建并启动 backend，在容器内检查 `/readyz`。两个阶段各 90 秒，镜像准备单独计时。[资源核验与中断重试](docs/TEST_PLAN.md#资源与中断验证)已受控通过。仍需实测 Docker 兼容性，独立验证宿主端口和代理。先查看[镜像构建边界](deploy/README.md#backend-镜像构建边界)，构建仍待使用隔离副本实测。不要与宿主机 API 同时占用 8000。前端仍单独启动。

两种 API 启动方式都应检查 [本机就绪探针](http://127.0.0.1:8000/readyz)。须返回 200、`status=ready` 且两项依赖的 `ok` 均为真。容器方式还要核对三个目标均在运行且健康。请勿分享原始探针错误详情。完整目标行为见 [ADR-008](docs/adr/ADR-008-development-startup.md)。

### 当前可观测的端点

| 端点 | 期望 |
|---|---|
| `GET /healthz` | 200，不查依赖 |
| `GET /readyz` | 依赖就绪 200，否则 503 + 逐项明细 |
| `GET /docs` | 接口文档（`APP_ENV=prod` 时关闭） |
| `/api/v1/*` | **全部 404**：P0 没有业务端点，这是设计要求 |

### 端口一览

| 服务 | 端口 | 状态 |
|---|---|---|
| frontend（开发） | 5173 | P0 已具备 |
| frontend（生产 Nginx） | 8080 | P8 定稿 |
| backend | 8000 | 宿主机示例默认回环，当前 Compose 映射 `8000:8000`，未限定回环，仅限隔离开发环境 |
| collector syslog udp / tcp | 1514、1515 仅作示例 | P3 按 [DEC-024](docs/ARCHITECTURE.md#414-入站端点归属) 分协议为设备分配端口，当前未开放 |
| collector http | 8081 仅作内部示例 | P3 规划，生产 Webhook 走 HTTPS 代理，当前未开放 |
| postgres | 127.0.0.1:5432 | P0 compose，仅本机 |
| redis | 127.0.0.1:6379 | P0 compose，仅本机 |

> **生产环境必须走 HTTPS。** 这不再只是安全建议：Refresh Token 的跨标签协调依赖 Web Locks API，而它只在 secure context（HTTPS / localhost）下存在。`http://内网IP:8080` 会直接降级，见 [ADR-001](docs/adr/ADR-001-refresh-single-flight.md)。

---

**首次建号**　迁移后，先按[权限初始化](scripts/README.md#预置权限初始化)核对角色，再按[管理员入口](scripts/README.md#首个平台管理员)通过独立进程和受控管道建号。开发启动不会自动执行。初始凭证禁止放进环境文件、命令行或聊天。

## 文档怎么用

**换人 / 换 AI 工具 / 开新对话时，从这两份开始：**

1. 人类：读完本文件 → [docs/INDEX.md](docs/INDEX.md) → 按需进入具体文档。
2. AI：读 `AGENTS.md`（规则）→ `docs/INDEX.md`（地图）→ `docs/PROJECT_CHARTER.md`（定位）→ `docs/DEVELOPMENT_PLAN.md`（现在处于哪一步）→ 本次任务相关的专项文档。

要加依赖、要跑测试、要判断"这个结论能不能对外说"，分别看 [DEPENDENCIES.md](docs/DEPENDENCIES.md)、[TEST_PLAN.md](docs/TEST_PLAN.md) §8、[ADR](docs/adr/)。

**文档不是交付完就冻结的产物。** 每次代码变更都必须同步更新对应文档，映射关系见 [AGENTS.md 的文档同步矩阵](AGENTS.md#5-文档同步矩阵本仓库最重要的纪律)。只改代码不改文档，视为任务未完成。

---

## 前端认证契约（P1 计划）

服务端对 Refresh Token 做**严格轮转**。每次刷新后旧 token 立即失效，无宽限窗口。再次使用已轮转的 token 视为重放，吊销同一用户的整条会话链（`user_id` 与 `family_id`）。其他撤销原因和过期按各自错误码处理。

因此客户端必须做到（完整设计见 [ADR-001](docs/adr/ADR-001-refresh-single-flight.md)）：

1. **同标签页单飞**　仅普通 Access Token 过期引发的刷新共用一个 Promise，避免重复发送。
2. **跨标签页互斥**：用 Web Locks 保证同一时刻只有一个标签在刷新；登录、刷新、退出共用互斥，持锁复核同一登录代次的共享完成标记。限时等候匹配的结果，拿不到就停止。换号时取消旧请求。结果未知时重登，不再尝试原凭证。
3. **结果广播**：通过 BroadcastChannel 把新 access token 与登出事件同步给其它标签。
4. **降级可用**：无 Web Locks / 无 BroadcastChannel 时有明确的降级路径与告警，**不假装支持多标签**。
5. **不碰明文**：Refresh Token 全程 HttpOnly，前端不读取、不传递、不落 storage；access token 只存内存。
6. **REUSED 是终态**：不重试、不自动重登，直接清空会话并提示"会话异常"。

> 为什么不为并发加宽限窗口：宽限等于允许多用一次旧 token，会直接削弱"发现凭证泄漏"这一唯一手段。宁可要求客户端排队，也不降低服务端检测强度——这是 `DEC-010` 的核心取舍。

### 账户安全与审计（P1 计划）

首次或重置后登录只能查看本人必要信息、改密和退出，改密后须重新登录。连续五次登录密码错误锁定账户。普通登出后，原 Access Token 最多还可使用 15 分钟。改密、重置、禁用或锁定提交后，新请求立即拒绝旧令牌，解锁不会恢复旧令牌。[ADR-005](docs/adr/ADR-005-account-lifecycle-and-audit.md) 说明了认证版本、审计事务和管理员恢复流程。

### 租户选择与授权（P1 计划）

每个标签页独立选择租户。后端逐请求校验成员关系、平台权限和资源归属。同一账号在 A 租户能登记设备，在 B 租户可能只有查看权。详见 [ADR-003](docs/adr/ADR-003-tenant-authorization-context.md) 和[权限矩阵](docs/DATA_MODEL.md) §3.6。

### 凭证和日志展示（待实现）

管理员提交初始或重置密码，服务端不回显。Webhook 路径凭证仅存摘要，遗失后更换。生产管理面和 Webhook 强制 HTTPS。管理端通过关联 ID 和最多 512 字符的脱敏预览追溯，不提供原始日志全文。[ADR-004](docs/adr/ADR-004-sensitive-data-boundary.md) 记录了交付与排障的取舍。

## 核心业务闭环（V1 的验收标准）

```
创建租户 → 创建设备 → 配置接入 → 发送日志 → 原始日志持久化
        → 解析与校验 ┬ 成功 → 标准事件 → 按目标转发 → 查看投递状态
                     └ 数据错误 → 只读隔离区 → 查看失败原因
```

两条路径共同计入质量报告。[隔离记录](docs/ARCHITECTURE.md#隔离终态与处置)不进入下游投递。

这条链路能重复跑通，加上租户隔离、重复消费、消费者崩溃恢复、下游故障恢复、Docker 干净环境部署等测试通过，才算 V1 完成。**不以页面数量验收。**

---

## 项目定位与许可

**这是一个求职作品集项目（portfolio project），不是商业产品。**
它用"MSSP 多租户安全日志接入"这个真实场景，完整走一遍工程流程：需求拆解 → 架构设计 → 工程化落地 → 测试 → 部署 → 复盘。目标是把工程能力（模块划分、可维护性、测试意识、文档沉淀、问题排查）练到位，并让每个技术决策都能被解释清楚。

- 不追求商业价值、市场曝光或用户增长，不做变现与运营设计
- 不承诺性能指标：没有实测数据就不写"高并发/零丢失"
- 详细定位、目标、面试素材规则见 [docs/PROJECT_CHARTER.md](docs/PROJECT_CHARTER.md)

**合规边界（不因定位变化而放宽）**：产品仅处理设备主动发送或客户明确授权的日志，**不包含任何网络监听、流量镜像或数据截获能力**，此边界不可由任何需求突破。

**许可证**：[MIT](LICENSE)。可自由使用、修改、商用，保留版权声明即可。

## 参与与规范

| 你想做什么 | 看哪份 |
|---|---|
| 提 bug / 提建议 | [Issue 模板](.github/ISSUE_TEMPLATE/) |
| 提交代码 | [CONTRIBUTING.md](CONTRIBUTING.md) |
| 报告安全漏洞 | [SECURITY.md](SECURITY.md)（**不要开公开 issue**） |
| 了解命名与提交规范 | [docs/CONVENTIONS.md](docs/CONVENTIONS.md) |
| 看改了什么 | [CHANGELOG.md](CHANGELOG.md) |
| 本地跑门禁 | `./scripts/check.sh`，与 CI 的覆盖差异见 [开源基线 §4](docs/OPEN_SOURCE_BASELINE.md#4-门禁说明) |

## 变更记录

- 2027-01-02 · V1.46 · 更新用户列表路由、进程内验证和用户创建交接。

- 2027-01-02 · V1.45 · 更新权限依赖与审计验证范围。

- 2027-01-02 · V1.44 · 同步首批请求级授权上下文验证与权限依赖交接。

- 2027-01-01 · V1.43 · 说明认证来源配置、请求校验和授权前置任务。

- 2027-01-01 · V1.42 · 同步本人改密与全设备旧会话失效的服务验证。

- 2027-01-01 · V1.41 · 同步当前登录退出服务验证和本人改密交接。

- 2026-12-31 · V1.40 · 同步严格轮转和重放处置的服务验证范围。

- 2026-12-31 · V1.39 · 同步普通登录首发与刷新协调义务。

- 2026-12-31 · V1.38 · 更新访问令牌实测与刷新交接。

- 2026-12-31 · V1.37 · 补充登录服务验证范围和签发待办。

- 2026-12-30 · V1.36 · 记录离线首建、凭证边界与登录待办。

- 2026-12-30 · V1.35 · 记录五个预置角色的初始化和管理员待办。

- 2026-12-30 · V1.34 · 登记登录审计服务与数据库提交验证。

- 2026-12-29 · V1.33 · P1-01 九表完成，下一步验证审计写入。

- 2026-12-29 · V1.32 · 登记刷新令牌表、验证和会话导读。

- 2026-12-29 · V1.31 · 同步租户成员表、部分唯一索引验证与下一步。

- 2026-12-28 · V1.30 · 同步角色关联表、验证结果和下一步。

- 2026-12-28 · V1.29 · 登记角色与权限表、迁移验证和模块导读。

- 2026-12-28 · V1.28 · 同步 P1 首批业务表与独立迁移验证范围。

- 2026-12-27 · V1.27 · 增加学习地图和按阶段查找模块导读的入口。
- 2026-12-27 · V1.26 · 更新开发入口，明确业务编码与完整部署验收的先后顺序。
- 2026-12-27 · V1.25 · 统一开发启动入口，说明工作区标签、旧卷保护与中断重试。
- 2026-12-27 · V1.24 · 登记容器内就绪探测、阶段限时与真实部署限制。
- 2026-12-27 · V1.23 · 更新开发启动时容器健康检查的验证范围。
- 2026-12-27 · V1.22 · 补充启动参数和工具检查的验证范围。
- 2026-12-26 · V1.21 · 分开应用、初始化和迁移凭证，补充已有配置切换与旧卷保护。
- 2026-12-26 · V1.20 · 区分 HTTP 协议日志与实际部署端口的验证范围。
- 2026-12-24 · V1.19 · 标明独立进程启停的验证范围。
- 2026-12-22 · V1.18 · 区分已验证的应用日志与待验的其他出口。
- 2026-12-19 · V1.17 · 更新独立 PostgreSQL 测试隔离进度。
- 2026-12-18 · V1.16 · 更新集成探活的隔离目标要求。

- 2026-12-16 · V1.15 · 区分初始化、迁移和应用身份，校正占位值说明。
- 2026-12-16 · V1.14 · DEC-029 区分标准事件转发与数据隔离路径。
- 2026-12-16 · V1.13 · DEC-028 登记发布版本保护决策。
- 2026-12-16 · V1.12 · DEC-027 登记设备模板绑定决策。
- 2026-12-15 · V1.11 · DEC-026 登记事件分页决策与学习笔记。
- 2026-12-14 · V1.10 · DEC-024 区分接收端口示例与当前实际部署。
- 2026-12-14 · V1.9 · P0.6-07 增加真实环境验收入口并标明未验证范围。
- 2026-12-14 · V1.8 · P0.6-06-C 区分手动核验和启动脚本目标，补充凭证、构建与就绪风险。
- 2026-12-13 · V1.7 · P0.6-05 区分重放、普通登出与敏感操作后的会话失效。
- 2026-12-13 · V1.6 · P0.6-03 登记 ADR-004 与凭证和日志展示计划。
