# SecData Hub

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)](pyproject.toml)
[![Node](https://img.shields.io/badge/node-%3E%3D20-brightgreen)](frontend/package.json)
[![Status](https://img.shields.io/badge/status-alpha-orange)](CHANGELOG.md)
[![CI](https://github.com/Jove669/secdata-hub/actions/workflows/ci.yml/badge.svg)](https://github.com/Jove669/secdata-hub/actions/workflows/ci.yml)

面向 MSSP 场景的私有化、多租户安全日志接入与标准化平台。统一接入不同企业客户的安全设备日志，完成解析、标准化、质量监控，并向客户现有 SIEM / SOC 转发。

> **English**: A multi-tenant security-log ingestion and normalization platform built as a **portfolio project** — demonstrating engineering process (requirement breakdown, module boundaries, reliability, testing, documentation) rather than commercial readiness. Asynchronous FastAPI + PostgreSQL + Redis Streams, four cooperating processes, single-machine Docker Compose deployment.

> **本仓库当前状态：P0 工程初始化已完成，业务功能尚未实现。**
> 已完成：可运行的后端骨架（探针 + 异步 DB/Redis 基础设施 + Alembic 基线）、前端工程骨架（Vite + Vue3 + TS + Element Plus + Pinia）、Docker Compose 编排、三个数据面进程入口、14 项单元测试。
> 未完成：认证/租户/设备/解析/转发等全部业务功能（P1 起）；`docker compose` 起栈与真实库迁移因开发机无 Docker 未验证。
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
├── .env.example               # 环境变量样例（P0 读取 / P1 预留 两段）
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
│   ├── adr/                   # 重要决策的完整论证（ADR-001 / ADR-002）
│   └── learning-notes/        # 技术学习笔记（每个模块一篇）
├── backend/                   # 管理 API（模块化单体）
│   ├── app/{main.py,api,core,models}
│   ├── migrations/            # Alembic（0001 空基线）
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
- Docker + Docker Compose（用于 PG / Redis；**未安装时只能跑单元测试**）

```bash
git clone https://github.com/Jove669/secdata-hub.git
cd secdata-hub
```

### 1. 配置

```bash
cp .env.example .env      # 生产必须修改数据库密码与所有密钥类变量
```

### 2. 后端

```bash
python -m pip install -e ".[dev]"     # 安装四个进程共用的分发包
python -m pytest -q                   # 单元测试（默认不连真实依赖）
```

### 3. 依赖服务（需要 Docker）

```bash
docker compose -f deploy/docker-compose.yml up -d postgres redis
./scripts/migrate.sh upgrade head     # 建库结构（P0 只有空基线）
SECDATA_INTEGRATION=1 python -m pytest -m integration   # 验证 PG/Redis 连通
```

### 4. 启动

```bash
# 管理 API → http://localhost:8000/healthz
cd backend && uvicorn app.main:app --reload

# 三个数据面进程（P0 只做冒烟，无监听循环）
python -m collector --once
python -m processor --once
python -m dispatcher --once

# 前端 → http://localhost:5173
cd frontend && npm install && npm run dev
```

### 5. 一起起（可选）

```bash
./scripts/dev.sh --with-api      # 依赖 + backend（前端仍单独 npm run dev）
```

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
| backend | 8000 | P0 已具备 |
| collector syslog udp / tcp | 1514 | P3（分配策略待 `OPEN-001`） |
| collector http | 8081 | P3 |
| postgres | 127.0.0.1:5432 | P0 compose，仅本机 |
| redis | 127.0.0.1:6379 | P0 compose，仅本机 |

> **生产环境必须走 HTTPS。** 这不再只是安全建议：Refresh Token 的跨标签协调依赖 Web Locks API，而它只在 secure context（HTTPS / localhost）下存在。`http://内网IP:8080` 会直接降级，见 [ADR-001](docs/adr/ADR-001-refresh-single-flight.md)。

---

## 文档怎么用

**换人 / 换 AI 工具 / 开新对话时，从这两份开始：**

1. 人类：读完本文件 → [docs/INDEX.md](docs/INDEX.md) → 按需进入具体文档。
2. AI：读 `AGENTS.md`（规则）→ `docs/INDEX.md`（地图）→ `docs/DEVELOPMENT_PLAN.md`（现在处于哪一步）→ 本次任务相关的专项文档。

要加依赖、要跑测试、要判断"这个结论能不能对外说"，分别看 [DEPENDENCIES.md](docs/DEPENDENCIES.md)、[TEST_PLAN.md](docs/TEST_PLAN.md) §8、[ADR](docs/adr/)。

**文档不是交付完就冻结的产物。** 每次代码变更都必须同步更新对应文档，映射关系见 [AGENTS.md 的文档同步矩阵](AGENTS.md#5-文档同步矩阵本仓库最重要的纪律)。只改代码不改文档，视为任务未完成。

---

## 前端认证契约

服务端对 Refresh Token 做**严格轮转**：每次刷新后旧 token 立即失效，无宽限窗口；已失效的 token 再次出现即判定凭证泄漏，吊销整条会话链（`family_id`）。

因此客户端必须做到（完整设计见 [ADR-001](docs/adr/ADR-001-refresh-single-flight.md)）：

1. **同标签页单飞**：所有 401 共用一个刷新 Promise，不并发刷新。
2. **跨标签页互斥**：用 Web Locks 保证同一时刻只有一个标签在刷新；拿到锁后先复核世代号，已被别的标签刷过就直接复用结果，不重复请求。
3. **结果广播**：通过 BroadcastChannel 把新 access token 与登出事件同步给其它标签。
4. **降级可用**：无 Web Locks / 无 BroadcastChannel 时有明确的降级路径与告警，**不假装支持多标签**。
5. **不碰明文**：Refresh Token 全程 HttpOnly，前端不读取、不传递、不落 storage；access token 只存内存。
6. **REUSED 是终态**：不重试、不自动重登，直接清空会话并提示"会话异常"。

> 为什么不为并发加宽限窗口：宽限等于允许多用一次旧 token，会直接削弱"发现凭证泄漏"这一唯一手段。宁可要求客户端排队，也不降低服务端检测强度——这是 `DEC-010` 的核心取舍。

## 核心业务闭环（V1 的验收标准）

```
创建租户 → 创建设备 → 配置接入 → 发送日志 → 原始日志持久化
        → 解析标准化 → 异常隔离 → 下游转发 → 查看投递状态与质量报告
```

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
| 本地跑门禁 | `./scripts/check.sh`（与 CI 同一套检查） |
