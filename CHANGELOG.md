# 变更记录

> 文档版本：V1.34
> 文档状态：部分实现
> 最后更新：2026-12-31
> 上级索引：[文档地图](docs/INDEX.md)

格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号在 `0.x` 阶段按「阶段完成」递增，不承诺 SemVer 稳定。

> 记录规则：只记**已完成且可验证**的变更。计划中的内容写进 [docs/DEVELOPMENT_PLAN.md](docs/DEVELOPMENT_PLAN.md)，不写在这里。

## [Unreleased]

### 安全

- 2026-12-27 · V1.30 · [资源归属和中断恢复](docs/TEST_PLAN.md#资源与中断验证)受控通过。开发启动只补缺失或已停止的目标，遇未标记卷停止，P0.6 进度 6/7。
- 2026-12-27 · V1.29 · [开发启动](docs/TEST_PLAN.md#分阶段启动验证)先确认依赖，再按需启动后端并检查 `/readyz`。增加镜像准备和各阶段时限，真实运行仍待验证。
- 2026-12-27 · V1.28 · [容器健康检查](docs/TEST_PLAN.md#容器健康验证)逐项核对服务和健康值，查询失败、服务缺失和等待超时不再落到成功提示。
- 2026-12-27 · V1.27 · [启动预检](docs/TEST_PLAN.md#启动预检验证)拒绝非法参数，识别 Docker 服务端和 Compose 能力故障。切换目录时避免误入其他工作区。
- 2026-12-26 · V1.26 · [开发凭证](docs/TEST_PLAN.md#开发凭证验证)按初始化、应用与迁移分开传入。旧配置须按[快速开始](README.md#快速开始)拆分并保留原卷，真实 Compose 与权限待验。
- 2026-12-26 · V1.25 · [Uvicorn HTTP 日志](docs/TEST_PLAN.md#http-输出验证)不再直接打印请求行、查询串及异常堆栈。按请求和追踪编号关联响应开始与中断。
- 2026-12-24 · V1.24 · [四个进程](docs/TEST_PLAN.md#独立进程启停验证)读取配置失败时只显示固定提示。数据面未知参数不再回显，后端启停失败不再向 Uvicorn 转发堆栈。
- 2026-12-24 · V1.23 · 重写[学习导读](docs/learning-notes/README.md#每轮怎么学)第 1～19 课及五篇专题。中文讲解放在对应源码上方，补齐失败示例与验证范围。
- 2026-12-24 · V1.22 · [标准日志](docs/TEST_PLAN.md#日志输出验证)不再直接打印 HTTP 客户端路径和查询串。运行日志写入失败只计数，保留原接口结果。
- 2026-12-22 · V1.21 · [过滤失败](docs/TEST_PLAN.md#过滤失败验证)时不再重复读取出错的追踪编号。参数校验详情无法安全生成时保留通用 400。
- 2026-12-22 · V1.20 · [管理 API](backend/app/api/errors.py)对参数校验失败和服务端异常返回固定错误说明和请求编号，500 可关联服务端追踪记录。
- 2026-12-22 · V1.18 · [应用日志](backend/app/core/logging.py)在输出前筛选字段，阻止未登记参数和异常原文进入 JSON 与控制台。
- 2026-12-22 · V1.16 · [HTTP 入口](backend/app/main.py)为每次请求独立生成追踪 ID，修复响应发送时请求编号提前丢失的问题。
- 2026-12-20 · V1.15 · [请求 ID 中间件](backend/app/main.py)替换重复或非法的编号，跨域预检也返回有效请求 ID。
- 2026-12-20 · V1.14 · [就绪探针](backend/app/api/health.py)按依赖状态返回固定详情，避免公开驱动异常。已验证合成故障。

### 测试

- 2026-12-22 · V1.19 · 补验[日志输入边界](docs/TEST_PLAN.md#日志输入边界验证)，开发计划分开显示阶段进度和日志验收进度。
- 2026-12-20 · V1.13 · 完成 P0-05，分别生成单元与独立 PostgreSQL 集成测试的[行覆盖率报告](docs/TEST_PLAN.md#后端分层覆盖率)，核对四个模块的缺行及 XML。
- 2026-12-20 · V1.11 · [测试库回收](backend/tests/pg_sandbox.py)增加待核验登记和重连复查，验证应用子进程中断与删除前后断连。
- 2026-12-19 · V1.10 · [并行隔离测试](backend/tests/integration/test_pg_parallel.py)验证两个进程可在独立临时实例中写入相同主键，任一实例回收后另一实例仍可读写。
- 2026-12-19 · V1.9 · [模式 B 测试](backend/tests/integration/test_pg_commit.py)验证主键竞争中等待方在锁释放后可继续写入，等待超时后整笔回滚，无遗留锁。
- 2026-12-19 · V1.8 · [模式 B 测试](backend/tests/integration/test_pg_commit.py)验证两条连接分别提交和回滚后，第三条连接只读到已提交的数据。补充独立 PostgreSQL 测试的本机运行条件。
- 2026-12-19 · V1.7 · [模式 A 夹具](backend/tests/pg_transaction.py)发现外层事务提前结束、合成表仍有写锁或已提交数据残留时，报错并拒绝后续用例复用该库。
- 2026-12-19 · V1.6 · [模式 A 测试](backend/tests/integration/test_pg_transaction.py)验证主键冲突后回滚到保存点，保留外层写入并恢复同一会话的读写。
- 2026-12-18 · V1.5 · [模式 A 测试](backend/tests/integration/test_pg_transaction.py)验证同一请求两次提交后外层事务仍有效，独立连接看不到本例写入。
- 2026-12-18 · V1.4 · [模式 A 测试](backend/tests/integration/test_pg_transaction.py)覆盖 FastAPI 请求正常返回和抛错后的回滚、依赖恢复与新连接复查。
- 2026-12-18 · V1.3 · PostgreSQL 探活每次取连接时复核身份和权限。原登记和运行清单须按[新格式](docs/TEST_PLAN.md#81-后端pytest)补齐四项。独立分权测试 17 条通过。
- 2026-12-18 · V1.2 · 三条后端探活增加[建连前目标检查](docs/TEST_PLAN.md#81-后端pytest)。开启后须显式提供登记与运行清单，新增 30 条单元测试。

### 文档

- 2026-12-31 · V1.34 · [开发流程](AGENTS.md#4-单个任务的工作流)补充影响分析、反例复核和重复失败排查。贡献指南增加本地测试隔离示例，PR 模板同步验证要求。
- 2026-12-30 · V1.33 · 补充[会话恢复与交接](AGENTS.md#11-会话恢复与交接)规则，明确外部操作结果未知时的核实步骤和输入变化后的复验要求。

- 2026-12-29 · V1.32 · [开发会话](AGENTS.md#41-方案与确认)按“继续”推进计划内一轮，技术冲突由至少两名子代理独立评审并讨论，主代理裁决。保留人工授权边界。

- 2026-12-27 · V1.31 · [学习地图](docs/learning-notes/README.md)把 28 节导读按阶段和功能分为 11 个模块，补上任务号、技术层、验证入口与后续写作示例。
- 2026-12-22 · V1.17 · 更新[实施阶段学习指导](docs/learning-notes/README.md#每轮怎么学)，明确中文注释、真实源码逐行讲解和失败场景。
- 2026-12-20 · V1.12 · 从第 33 轮起按[任务风险](AGENTS.md#0-分工与职责)安排独立只读评审，由主代理统一验证并汇总。
- 2026-12-16 · V1.1 · 更新 [AI 协作规则](AGENTS.md)、[每轮备份](docs/CONVENTIONS.md#43-每轮备份)和[分阶段学习指导](docs/learning-notes/README.md#每轮怎么学)。本次仅更新文档。
- 2026-12-13（P0.6-01）校正 P0 工程骨架及未验收项，补记 [两次 GitHub Actions 成功记录](docs/TEST_PLAN.md#83-ci)，同步模块 README、门禁范围、依赖路径和决策索引。未变更软件版本。

---

## [0.2.0] - 2026-12-10

开源门面与初期规范化。**无业务功能变更**。

### Added

- `LICENSE`（MIT），版权署名 `Jove`
- `CONTRIBUTING.md` / `SECURITY.md` / `CODE_OF_CONDUCT.md` / 本文件
- `.github/workflows/ci.yml`：后端（ruff + pytest，Python 3.11/3.12/3.13 矩阵）与前端（typecheck / format / build）两个 job
- `.github/ISSUE_TEMPLATE/`（Bug / Feature）与 `pull_request_template.md`
- `docs/CONVENTIONS.md`：目录、命名、分支、提交、API、数据库、环境变量、文档版本规范
- `docs/OPEN_SOURCE_BASELINE.md`：门面建设方案、优先级分档、GitHub 仓库设置清单
- `scripts/check.sh`：一条命令跑完本地全部门禁
- **`scripts/check.sh` 内置隐私与凭证扫描**：自定义名单 `.pii-denylist`（本机文件，不入库）+ 通用模式（QQ/163 邮箱、私钥、AWS/GitHub/Google 令牌），同时扫**工作区文件与全部历史提交**；误报可用 `pii-ignore` 跳过
- `.pii-denylist.example`：隐私名单模板与使用说明

### Changed

- 项目定位调整为**求职作品集**（`DEC-013`）：`PRODUCT_PLAN.md` §15 商业模式与市场验证停用
- `pyproject.toml` 补 `license` / `readme` / `authors` / `keywords` / `classifiers` / `urls`
- `frontend/package.json` 补 `license`，声明 `engines.node`
- `docker-compose.yml`：`POSTGRES_PASSWORD` 改为**必填**（未设置时 compose 直接报错，不再静默使用默认弱口令）
- `.gitignore` 补密钥与临时目录模式（`*.pem` / `*.key` / `secrets/` 等）
- 脚本补执行位（`scripts/*.sh`），Linux/macOS 可直接 `./scripts/check.sh`
- 空目录补 `.gitkeep`，使 clone 后的目录结构与文档描述一致
- 版本号 `0.1.0` → `0.2.0`；分支 `master` → `main`

### Security

- 安全漏洞与行为准则举报**不使用公开邮箱**，统一走 GitHub 私密渠道（Security → Report a vulnerability），避免维护者邮箱被爬取
- `pyproject.toml` 的 `authors` 不再包含邮箱字段

### Fixed

- 仓库缺少许可证与协作文件，无法作为公开仓库使用
- `docs/PRODUCT_PLAN.md` 的定价/市场验证内容与作品集定位冲突

---

## [0.1.0] - 2026-12-08

P0 工程初始化完成。

### Added

- 单 Python 分发包承载四个进程：`backend`（管理 API）、`collector`、`processor`、`dispatcher`（`DEC-012`）
- FastAPI 骨架：`/healthz`（不查依赖）/ `/readyz`（查 PG + Redis）、请求 ID 中间件、CORS、结构化日志
- 基础设施：Pydantic Settings 单一配置入口、异步 SQLAlchemy 引擎与会话、Redis 客户端与探活
- Alembic 空基线迁移（`0001`），`upgrade` / `downgrade` 离线验证通过
- Pytest 分层（`unit` / `integration` / `e2e`），14 项单元测试通过、3 项集成用例按依赖可用性跳过
- 前端骨架：Vite + Vue 3 + TypeScript + Element Plus + Pinia，构建通过
- `deploy/docker-compose.yml`（PostgreSQL 16 / Redis 7 / backend，含 healthcheck 与健康依赖）、`Dockerfile.backend`
- `scripts/dev.sh` / `migrate.sh` / `seed.py`（种子数据占位）
- 文档体系：`PRODUCT_PLAN` / `ARCHITECTURE` / `DATA_MODEL` / `API_SPEC` / `TEST_PLAN` / `DEVELOPMENT_PLAN` / `INDEX` / `DEPENDENCIES` / `P0_BASELINE` / 2 份 ADR / 4 篇学习笔记
- 决策记录 `DEC-001`~`012`（含 3 项明确标注残留风险）

### Known limitations

- `docker compose up` 与对真实 PostgreSQL 的迁移**未验证**（开发机无 Docker）
- 三条集成测试未执行
- 未配置 CI（本次 0.2.0 补上）
