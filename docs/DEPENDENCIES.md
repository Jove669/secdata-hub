# 依赖清单

> 文档版本：V1.38
> 文档状态：部分实现
> 最后更新：2026-12-31
> 上级索引：[INDEX.md](INDEX.md)　｜　规则来源：[AGENTS.md](../AGENTS.md) §2.1

本文件是**第三方依赖的唯一登记处**。任何 `package.json` / `pyproject.toml` / `requirements.txt` 里的依赖，必须在此有对应行。**未登记即视为未获批**，代码审查可直接打回。

---

## 1. 登记规则

1. 新增依赖前：按 `AGENTS.md` §2.1 在方案中单独列出（用途、为什么现有依赖做不到、被否决的替代），等确认。
2. 确认后：先加到本文件，再改依赖文件。**顺序不能反**。
3. 每行必须写明"引入阶段"，避免 P0 就把 P8 的东西装进来。
4. Python 依赖范围见根目录 [pyproject.toml](../pyproject.toml)，当前没有 Python 锁文件。前端声明见 [package.json](../frontend/package.json)，解析版本见 [package-lock.json](../frontend/package-lock.json)。
5. 移除依赖时：删行，并在 §6 变更记录留一条（否则没人知道为什么少了一个）。
6. 许可证不明或 copyleft 的依赖，必须在备注中标注，交付前需法务确认（私有化商业产品）。

---

## 2. 后端运行时（Python）

| 依赖 | 用途 | 引入阶段 | 状态 | 备注 |
|---|---|---|---|---|
| setuptools ≥75 | 构建后端（`package-dir` 映射四包） | P0 | ✅ 已引入 | `DEC-012`；单分发包 |
| fastapi | 管理 API 框架 | P0 | ✅ 已引入 | 实测 0.136.1 |
| uvicorn | ASGI 服务器 | P0 | ✅ 已引入 | `[standard]` 附加 watchfiles 等。已验生命周期与 HTTP/1.1 输出，协议实现随现有依赖安装 |
| pydantic | 请求/响应校验 | P0 | ✅ 已引入 | 实测 2.13.4 |
| pydantic-settings | 环境变量配置 | P0 | ✅ 已引入 | 应用读取分项配置或独立 URL，在线迁移只读进程环境，启动预检单独比对文件值 |
| sqlalchemy | ORM（异步） | P0 | ✅ 已引入 | 实测 2.0.49；不混用第二套 ORM |
| alembic | 数据库迁移 | P0 | ✅ 已引入 | 唯一迁移工具 |
| asyncpg | PostgreSQL 异步驱动 | P0 | ✅ 已引入 | 实测 0.32.0 |
| redis（redis-py） | Redis 客户端（P0 仅探活） | P0 | ✅ 已引入 | 消息队列用法 P3/P5；封装在 `app/core/redis_client.py` |
| structlog | 结构化日志 | P0 | ✅ 已引入 | JSON 和控制台共用字段过滤，已验证现有操作和写入故障及四进程启停 |
| argon2-cffi | 首建的带盐 Argon2id 哈希与登录校验 | P1 | ✅ 已引入 25.1.0（MIT） | 2026-12-30 第 60 轮，单独说明用途与代价后按继续指令引入。见 ADR-004 |
| PyJWT | 访问令牌签名和验签，不用于刷新凭证 | P1 | ✅ 已引入 2.15.1（MIT），pip check 通过 | 2026-12-31 第 62 轮单独确认 2.x。复用标准库支持的 HS256，无额外算法包，需跟踪安全更新。DEC-006、ADR-005 |
| cryptography | 下游凭证对称加密 | P6 | 计划中 | 密钥来自环境变量 |
| python-multipart | 文件上传（报告导出） | P7 | 待定 | 仅需要时加 |

## 3. 前端

| 依赖 | 用途 | 引入阶段 | 状态 | 备注 |
|---|---|---|---|---|
| vue | 前端框架 | P0 | ✅ 已引入 | 3.5.x；构建通过（1,628 modules） |
| vue-router | 路由与守卫 | P0 | ✅ 已引入 | 守卫只做粗判，不承担权限 |
| pinia | 状态管理（access token 存内存） | P0 | ✅ 已引入 | token **不得**持久化到 storage |
| element-plus | 后台组件库 | P0 | ✅ 已引入 | 当前**全量引入**，首包 1.07 MB；P7 前改按需 |
| vite | 构建与 dev server | P0 | ✅ 已引入 | 6.x |
| @vitejs/plugin-vue | Vue SFC 编译 | P0 | ✅ 已引入 | |
| typescript | 类型系统 | P0 | ✅ 已引入 | 声明 `^5.7.2`，锁定 `5.9.3` |
| vue-tsc | `*.vue` 类型检查（`--noEmit`） | P0 | ✅ 已引入 | 构建前门禁 |
| @types/node | `vite.config.ts` 所需的 Node 类型 | P0 | ✅ 已引入 | 缺它类型检查直接报 TS2688 |
| prettier | 代码格式化 | P0 | ✅ 已引入 | 行宽 100、双引号 |
| vitest | 前端单元测试（纯逻辑） | P1 | 计划中 | 只测纯函数/状态机，**不承担跨标签验收** |
| @playwright/test | 前端 E2E、真实浏览器多标签并发 | P1 | ✅ 已确认（`DEC-011`） | V1 只要求 Chromium；见 [ADR-002](adr/ADR-002-playwright-browser-e2e.md) |
| eslint | TS/Vue 静态检查 | 未排期 | 待定 | 基础 CI 已使用 prettier + vue-tsc，未引入 eslint |

## 4. 测试与基础设施

| 项 | 用途 | 引入阶段 | 状态 | 备注 |
|---|---|---|---|---|
| pytest | 后端单元 + 集成测试 | P0 | ✅ 已引入 | **后端测试的唯一运行器**；P0 实测 14 passed / 3 skipped |
| pytest-asyncio | 异步用例（`asyncio_mode=auto`） | P0 | ✅ 已引入 | 需显式 `asyncio_default_fixture_loop_scope` |
| pytest-cov | 覆盖率 | P0 | ✅ 已引入 | [分层缺行与 XML](TEST_PLAN.md#后端分层覆盖率) 已实测。`source_dirs` 需要其依赖 coverage.py ≥7.8。P5 后收集基线，门槛待 P8 定 |
| httpx | ASGI 内联客户端与真实 HTTP 请求 | P0 | ✅ 已引入 | 现有 `ASGITransport` 不起端口。07 另用普通网络客户端验证实际服务，待实测 |
| ruff | Python lint + format | P0 | ✅ 已引入 | 替代 black+flake8+isort；需 `known-first-party` 声明四包 |
| Playwright Chromium 二进制 | E2E 浏览器 | P1 | ✅ 已确认 | 约 150 MB；CI 需缓存 |
| PostgreSQL 16 | 主数据库 | P0 | 16.16 本机分权已验，Compose 待验 | TC-DB-002～010 使用同版本系列自带的 initdb、pg_ctl 与 postgres。部署镜像 `postgres:16-alpine`，仅绑 127.0.0.1 |
| Redis 7 | Streams / 缓存 | P0 | 计划中（compose 已定义） | 镜像 `redis:7-alpine`，`appendonly yes` |
| Docker Engine 与 Docker Compose 插件 | 开发环境启动、状态查询和构建 | P0 | 已受控验证启动、归属、就绪与恢复，实际环境待验 | 需可用的 Docker CLI、目标守护进程、Compose 多个 `--env-file`、`config --quiet`、`config --format json` 及 `ps --all --no-trunc --format json`、按需拉取与构建、`config --hash=*`、`up --no-start --no-recreate`、资源标签与 inspect、按完整 ID 启动、按容器 ID 执行 `docker exec -i`。后端镜像须能执行 Python 标准库探测程序。验收时记录版本与能力 |
| Bash | 执行现有开发脚本 | P0 | 脚本已提供，兼容性待验 | Linux 为标准路径，Windows 推荐 WSL2。原生 PowerShell 走手动命令，Git Bash 另验 |
| Prometheus + Grafana | 指标与看板 | P7 | 计划中 | 镜像进 `deploy/` |

---

## 5. 分工边界（避免"两套测试互相甩锅"）

| 测试类型 | 运行器 | 负责 | 不负责 |
|---|---|---|---|
| 后端单元 / 集成 / 接口端到端 | **Pytest** | 解析器、权限、状态机、Redis 语义、数据库约束、API 出入参、租户隔离与审计 | 浏览器行为、Cookie 实际属性、跨标签 |
| 前端单元 | **Vitest** | 纯函数、世代复核逻辑、重试上限 | 跨标签互斥（Mock 环境无真实锁） |
| 前端 E2E | **Playwright** | 登录/刷新真实流程、`TC-AUTH-023~032`、A5/A6 验收证据 | 后端业务逻辑（不替代 Pytest） |

三者的结果都要进 CI，**任一失败不得被其他绿灯掩盖**。

[租户隔离验收矩阵](TEST_PLAN.md#分阶段验收矩阵)按真实资源安排执行。单元测试覆盖权限与条件构造，集成测试使用真实 API、隔离的 PostgreSQL 和对应阶段迁移，读回实际记录核对归属、审计及拒写。涉及接入与队列的分支还需 Collector 和真实 Redis，投递链路使用 Dispatcher 与模拟下游。只读投递列表等独立接口可用真实测试库中的受控数据。

按 [ADR-006](adr/ADR-006-test-database-isolation.md) 和 [TC-DB 验收表](TEST_PLAN.md#数据库隔离验收) 分工。Pytest 与 pytest-asyncio 管理用例、异步资源与清理。SQLAlchemy 2 与 asyncpg 支持 A 的保存点和 B 的独立事务。Alembic 负责阶段迁移及 C 的版本往返。pytest-cov 单独报告覆盖率。应用账号不承担临时库创建与回收，缺少受控测试环境时记录阻塞。探活目标校验使用 Python 3.11 标准库 `tomllib` 与已有依赖，模式 A 已用 SQLAlchemy 2 的 `AsyncSession`、`NullPool` 和现有 FastAPI、httpx 验证回滚、主动提交、保存点恢复与越界保护，模式 B 复用现有 SQLAlchemy 会话与 asyncpg，已验证独立事务提交与回滚、主键竞争、锁等待超时和双进程隔离。回收测试复用 asyncpg 和标准库，验证占用、断连与应用子进程中断。

P0.6-06-A 按[测试库分权](adr/ADR-006-test-database-isolation.md#测试库分权)使用 PostgreSQL 自带的角色、授权和系统目录复核权限。06-C 已分离进程配置并受控验证，07 在真实环境复验。测试分层与依赖不变。

依赖未就绪时记录阻塞原因和负责阶段。到期的集成测试被跳过、未收集或只跑了单元测试，均不能作为该阶段通过证据。Vitest、Playwright 的职责及浏览器验收要求保持不变。

[DEC-018 / ADR-007](adr/ADR-007-safe-logging-and-errors.md) 复用 structlog、Python 标准 logging 和 ContextVar。FastAPI 与 Pydantic 负责校验，应用按契约映射错误。Uvicorn、SQLAlchemy、Redis 客户端及代理输出须分别核验。由 Pytest 覆盖字段、接口、独立进程和真实依赖分支，代理验收按 [TEST_PLAN §3.10](TEST_PLAN.md#日志与异常安全验收) 使用真实部署。当前不新增采集或追踪组件。

[DEC-019 / ADR-008](adr/ADR-008-development-startup.md) 将开发脚本的受控进程测试和真实 Compose 验收分开。前者可用已有 Pytest 驱动脚本并控制输入，后者必须核对真实容器、存储、镜像和 HTTP 观察结果。未增加第三方库或额外脚本运行器。

[P0.6-07](TEST_PLAN.md#真实环境验收流程) 在 P8 开头恢复，使用现有 Pytest 验证三条探活。真实 HTTP 可用不带 `ASGITransport` 的 httpx，分别直连 backend 与访问 Vite 开发代理。Node 和 npm 按前端锁文件准备环境。只读 Redis 探活不清库。Compose、迁移与回收分别核对真实资源。P0 的代理验证不涉及浏览器交互，P1-21 起仍须用 Playwright 验证浏览器行为。

[DEC-020](ARCHITECTURE.md#调度与业务领取) 复用 PostgreSQL 行锁、条件更新与事务，Redis 7 的消费组、`XAUTOCLAIM` 和 `XACK`。Pytest 单元测试覆盖状态与时间边界。[故障矩阵](TEST_PLAN.md#原始日志故障矩阵)使用隔离的真实 PostgreSQL、Redis 与独立进程，跨连接提交与回滚按模式 B 核验。尚未实施，未增加运行器或外部调度服务。

[DEC-025](ARCHITECTURE.md#原始日志批量写入) 使用 Python 标准库 asyncio 的有界队列、单调时钟与应用层字节计数，复用 SQLAlchemy、asyncpg 和 PostgreSQL 事务。用 Pytest 控制时间边界，按模式 B 真实验证提交、断连与恢复。未新增本地缓存组件或第三方依赖。

[DEC-026](ARCHITECTURE.md#事件列表分页) 采用 Python 标准库 `hmac`、`hashlib`、`base64`、`json` 处理签名游标，复用 PostgreSQL 复合索引与 SQLAlchemy 行值比较。配置独立签名密钥的交付与轮换在 P3-09 验证。沿用 Pytest、Vitest、Playwright 分工，未引入分页库或新服务。

[DEC-027](ARCHITECTURE.md#设备模板绑定) 复用 PostgreSQL 行锁、部分唯一索引、复合外键和 Alembic。历史区间由切换事务维护，不引入扩展或缓存通知服务。测试分工见[设备绑定验收](TEST_PLAN.md#设备绑定验收)。

[DEC-028](ARCHITECTURE.md#模板发布事务) 使用 PostgreSQL 16 自带的 PL/pgSQL 触发器、行锁、CHECK 和部分唯一索引，由 Alembic 管理。迁移身份与运行身份分离。沿用 Pytest、Vitest、Playwright 分工，见[发布验收](TEST_PLAN.md#模板发布验收)。无需新增扩展、包或服务。

[DEC-029](ARCHITECTURE.md#隔离终态与处置) 复用 PostgreSQL 约束和事务、Redis Streams、既有维护授权及测试运行器。[隔离区验收](TEST_PLAN.md#隔离区验收)不引入重处理队列、新服务或第三方依赖。

---

## 6. 变更记录

| 日期 | 变更 | 决策 |
|---|---|---|
| 2026-12-31 | 第 62 轮先登记 PyJWT 2.x，用于 15 分钟访问令牌，避免自行实现 JWT。 | 项目负责人单独确认，P1-04 |
| 2026-12-31 | 登录复用首建的 argon2-cffi，未新增或升级包。 | ADR-004、005 |
| 2026-12-30 | 首建采用 argon2-cffi 25.1.0，间接依赖 argon2-cffi-bindings 26.2.0（MIT）、cffi 2.1.1（MIT-0）、pycparser 3.12（BSD-3-Clause）。版本与许可证按本机包元数据核对，pip check 通过 | DEC-031、ADR-004。已有栈未提供 Argon2id，通用快速摘要不适合密码 |
| 2026-12-27 | 后置整套部署验收，保留功能所需的真实依赖与原测试分工。未增加云平台或本机虚拟化依赖 | [分版本验证](TEST_PLAN.md#分版本验证) |
| 2026-12-27 | 沿用现有 Docker CLI、Compose 和 Python 标准库，核对工作区和存储归属，未增加依赖 | [资源与中断验证](TEST_PLAN.md#资源与中断验证) |
| 2026-12-27 | 使用现有 Compose、Docker CLI 与 Python 标准库校验启动顺序、时限和容器内 HTTP 就绪，无新增依赖 | [启动验证](TEST_PLAN.md#分阶段启动验证) |
| 2026-12-27 | Python 标准库解析 Compose JSON 数组或逐行输出，用单调时钟限制健康等待，无依赖增减 | [容器健康验证](TEST_PLAN.md#容器健康验证) |
| 2026-12-27 | 使用 Python 标准库、Bash 与已有 Pytest 验证工具故障，不新增依赖 | [预检记录](TEST_PLAN.md#启动预检验证) |
| 2026-12-26 | 使用现有 pydantic-settings、SQLAlchemy 与 Bash 验证凭证分离，补记 Compose 能力，无依赖增减 | [受控验证](TEST_PLAN.md#开发凭证验证) |
| 2026-12-26 | 使用现有 Uvicorn 的 httptools 与 h11 两条 HTTP 解析路径，无依赖增减 | [实测](TEST_PLAN.md#http-输出验证) |
| 2026-12-24 | 复用 Uvicorn、structlog 和 Python 标准库验证四个进程的启停，无依赖增减 | [实测](TEST_PLAN.md#独立进程启停验证) |
| 2026-12-24 | 复用 structlog、标准 logging、asyncio 和 httpx 验证运行日志输出失败，无依赖增减 | [实测](TEST_PLAN.md#日志输出验证) |
| 2026-12-22 | 使用现有 structlog 和 Python 标准库验证字段过滤，无依赖增减 | [实测](TEST_PLAN.md#日志字段过滤验证) |
| 2026-12-20 | P0-05 用现有 pytest-cov 7.1.0 和 coverage.py 7.18.0 验证四个模块，无依赖增减 | [实测](TEST_PLAN.md#后端分层覆盖率) |
| 2026-12-20 | TC-DB-010 使用既有 asyncpg、PostgreSQL 系统视图与 Python 标准库，无依赖增减 | [实测](TEST_PLAN.md#81-后端pytest) |
| 2026-12-19 | TC-DB-009 复用 Python 标准库 `multiprocessing`、`concurrent.futures` 与既有 PostgreSQL 测试环境，无依赖增减 | [实测](TEST_PLAN.md#81-后端pytest) |
| 2026-12-19 | TC-DB-008 使用标准库 asyncio.TaskGroup 和 PostgreSQL 内置的 pg_blocking_pids、pg_locks 与 lock_timeout，无依赖增减 | [实测](TEST_PLAN.md#81-后端pytest) |
| 2026-12-19 | TC-DB-007 复用 PostgreSQL 16、SQLAlchemy 和 asyncpg，无依赖增减 | [实测](TEST_PLAN.md#81-后端pytest) |
| 2026-12-19 | TC-DB-006 复用 SQLAlchemy 连接事件和 PostgreSQL 内置视图 `pg_locks`，无依赖增减 | [实测](TEST_PLAN.md#81-后端pytest) |
| 2026-12-19 | TC-DB-005 使用已有 SQLAlchemy 异常类型与 PostgreSQL 错误码，无依赖增减 | [实测](TEST_PLAN.md#81-后端pytest) |
| 2026-12-18 | TC-DB-004 使用 PostgreSQL 16 内置事务编号与已有依赖，无增减 | [实测](TEST_PLAN.md#81-后端pytest) |
| 2026-12-18 | TC-DB-003 复用已有依赖与 PostgreSQL 16 | [实测](TEST_PLAN.md#81-后端pytest) |
| 2026-12-18 | TC-DB-002 使用 PostgreSQL 16 自带工具及既有驱动，无新增依赖 | [实测](TEST_PLAN.md#81-后端pytest) |
| 2026-12-18 | TC-DB-001 已接入探活，未增减依赖 | [ADR-006](adr/ADR-006-test-database-isolation.md) |
| 2026-12-16 | 细化测试角色分工，复用 PostgreSQL 16，无增减 | [ADR-006](adr/ADR-006-test-database-isolation.md#测试库分权) |
| 2026-12-16 | DEC-029 复用既有验证与维护机制，无新增 | [隔离区验收](TEST_PLAN.md#隔离区验收) |
| 2026-12-16 | DEC-028 复用 PostgreSQL 16 和 Alembic，无新增 | [发布验收](TEST_PLAN.md#模板发布验收) |
| 2026-12-16 | DEC-027 沿用 PostgreSQL 行锁与索引，无新增 | [设备绑定验收](TEST_PLAN.md#设备绑定验收) |
| 2026-12-15 | DEC-026 登记游标签名与分页验证的现有依赖，无新增 | [事件分页验收](TEST_PLAN.md#事件分页验收) |
| 2026-12-15 | DEC-025 明确批量写入与故障验证的依赖，无新增 | [批量写入验收](TEST_PLAN.md#批量写入验收) |
| 2026-12-14 | DEC-020 说明消费恢复与故障验证所用的现有依赖，无依赖增减 | [原始日志故障矩阵](TEST_PLAN.md#原始日志故障矩阵) |
| 2026-12-14 | P0.6-07 补充进程内测试和真实网络客户端的职责，未增减依赖 | [TEST_PLAN §3.12](TEST_PLAN.md#真实环境验收流程) |
| 2026-12-14 | P0.6-06-C 补记现有 Docker、Compose 与 Bash 环境要求及测试分工 | [DEC-019 / ADR-008](adr/ADR-008-development-startup.md) |
| 2026-12-14 | P0.6-06-B 登记现有日志工具与分阶段验证职责，依赖清单不变 | [DEC-018 / ADR-007](adr/ADR-007-safe-logging-and-errors.md) |
| 2026-12-13 | P0.6-06-A 补充隔离测试和报告分工，不增删第三方依赖 | [DEC-017 / ADR-006](adr/ADR-006-test-database-isolation.md) |
| 2026-12-13 | P0.6-04 对齐租户隔离各层真实依赖，不增删第三方依赖 | [TEST_PLAN §3.2](TEST_PLAN.md#分阶段验收矩阵) |
| 2026-12-13 | P0.6-01 校正依赖文件路径与 TypeScript 版本，注明基础 CI 范围。依赖未增删。 | `DEC-012` |
| 2026-12-08 | P0 落地：Python 侧 10 项、前端 10 项、测试 5 项状态改为已引入；新增 setuptools / ruff / vue-tsc / @types/node / prettier 登记；补 eslint 为待定 | `DEC-012` / [P0_BASELINE.md](P0_BASELINE.md) |
| 2026-12-08 | 首次建立依赖清单；确认 `@playwright/test` + Chromium 为正式测试依赖（V1 只要求 Chromium） | `DEC-011` / [ADR-002](adr/ADR-002-playwright-browser-e2e.md) |
