# SecData Hub 开发计划与进度

> 文档版本：V1.56
> 文档状态：部分实现
> 最后更新：2026-12-27
> 上级索引：[INDEX.md](INDEX.md)　｜　路线图来源：[PRODUCT_PLAN.md](PRODUCT_PLAN.md) 第 16 章

**这份文件是「现在到哪了」的唯一准据。** 每次任务开始前先看 §1 进度表；任务结束必须更新勾选、进度表、变更日志。文档与代码不一致时，以本文件的勾选状态 + 代码实际存在为准。

---

## 1. 进度看板

| 阶段 | 名称 | 状态 | 开始 | 完成 | 备注 |
|---|---|---|---|---|---|
| P0 | 工程初始化 | 🟨 骨架已交付，待补实现与验收 | 2026-12-08 | — | [P0 交付记录 §6](P0_BASELINE.md) 已核验 P0-05、09，列出剩余项，跟踪见 P0.6-06、07 |
| P0.5 | 开源门面与规范化 | 🟩 已完成 | 2026-12-10 | 2026-12-10 | [基础 CI 已通过](TEST_PLAN.md#83-ci)，后台设置余项见 [开源基线 §1](OPEN_SOURCE_BASELINE.md) |
| P0.6 | 基线整改与开发准备 | 🟨 进行中 | 2026-12-13 | — | 大任务 6/7。数据库隔离和覆盖率已验，日志与异常通过 11/11，启动脚本受控通过 10/10。剩余 [07 真实环境验收](TEST_PLAN.md#真实环境验收流程) |
| P1 | 认证 / 租户 / 权限 | ⬜ 未开始 | — | — | 已有 DEC-006 至 DEC-011、DEC-014 至 DEC-016、DEC-021，验收与实现依赖见 P0.6 |
| P2 | 设备与接入配置 | ⬜ 未开始 | — | — | 按 DEC-024 登记设备与端点，默认关闭接入 |
| P3 | Collector 与原始日志 | ⬜ 未开始 | — | — | 按 DEC-024 复核归属，按 DEC-025 批量写入，按 DEC-026 查询原始日志，P3-06 按 DEC-020、021 同事务写元数据与正文 |
| P4 | 解析引擎与模板 | ⬜ 未开始 | — | — | 按 DEC-027、028 实施绑定与发布保护，P4 设计待决项已清空 |
| P5 | 消息处理可靠性 | ⬜ 未开始 | — | — | DEC-020 设计已确认，待实现与故障验证，本项目技术核心 |
| P6 | 下游转发 | ⬜ 未开始 | — | — | DEC-022、023 已定稿，Syslog 输出待实现，P6-10 联验保留策略 |
| P7 | 质量看板与报告 | ⬜ 未开始 | — | — | 依赖 P3–P6 数据积累，按 DEC-029 验证隔离统计 |
| P8 | 测试 / 部署 / 演示 | ⬜ 未开始 | — | — | 需要前序全部完成 |

状态图例：⬜ 未开始　🟨 进行中　🟩 已完成　🔴 阻塞

**当前进度**　P0.6-01 至 06 已完成。[07 真实环境验收](TEST_PLAN.md#真实环境验收流程)设计已定，尚未执行。全局复审后的首项整改已定稿 [DEC-020](ARCHITECTURE.md#调度与业务领取)，第二项 [DEC-021](ARCHITECTURE.md#数据到期与清理) 已定稿。第三项 [DEC-022](ARCHITECTURE.md#投递事务) 明确逐目标投递、并发重试和汇总。[DEC-023](ARCHITECTURE.md#syslog-输出契约) 已确定 Syslog 标准事件 JSON 输出。[DEC-024](ARCHITECTURE.md#414-入站端点归属) 已确定设备识别与端点归属。[DEC-025](ARCHITECTURE.md#原始日志批量写入) 已确认写入模式。[DEC-026](ARCHITECTURE.md#事件列表分页) 已确定分页方式，P3 的待决设计已清空。[DEC-027](ARCHITECTURE.md#设备模板绑定) 已确定首次领取固定绑定。[DEC-028](ARCHITECTURE.md#模板发布事务) 已确定发布保护。[DEC-029](ARCHITECTURE.md#隔离终态与处置) 已确认 V1 隔离区只读。已登记的 11 项设计决策全部定稿，[跨模块联合终审](#跨模块联合终审)已完成，[测试库分权](adr/ADR-006-test-database-isolation.md#测试库分权)设计已定。P0-05 的 TC-DB-001 已在三条探活入口通过单测。TC-DB-002 已通过独立 PostgreSQL 16 分权实测。TC-DB-003～006 已在合成表验证模式 A 的回滚、会话提交、保存点恢复与越界保护。TC-DB-007～009 已验证模式 B 提交、回滚、锁竞争、超时与并行隔离。TC-DB-010 已验证清理归属与应用子进程中断后的回收。[后端分层覆盖率](TEST_PLAN.md#后端分层覆盖率)已核验，P0-05 已完成。06-B 已验证就绪探针、请求 ID、[独立追踪](TEST_PLAN.md#请求追踪隔离验证)、[日志字段过滤](TEST_PLAN.md#日志字段过滤验证)、[异常输入边界](TEST_PLAN.md#日志输入边界验证)、[管理接口错误](TEST_PLAN.md#管理接口错误验证)、[过滤失败时的处理](TEST_PLAN.md#过滤失败验证)和[输出失败与标准日志](TEST_PLAN.md#日志输出验证)。[四个独立进程的启停与配置故障](TEST_PLAN.md#独立进程启停验证)和 [Uvicorn HTTP 输出](TEST_PLAN.md#http-输出验证)已验，P0-09 完成。06-C 已完成凭证配置分离和[受控预检](TEST_PLAN.md#开发凭证验证)，[启动参数与工具检查](TEST_PLAN.md#启动预检验证)已受控通过。[容器健康复核](TEST_PLAN.md#容器健康验证)已受控通过。[分阶段启动与 API 就绪](TEST_PLAN.md#分阶段启动验证)已受控通过，[资源归属、冲突和中断恢复](TEST_PLAN.md#资源与中断验证)已受控通过。下一项是 07。P0 待补验，P1 未开始。

---

## 2. 阻塞项（未解决前不得进入对应阶段）

原 11 项 `OPEN` 已定稿。[终审清单](#跨模块联合终审)第 01 项已补设计，待实施验收。其余[按任务查终审事项](#按任务查终审事项)。实施前置条件仍按 §1、§3 核查，包括 P0.6-07 实测，以及 P5-07 处理死信恢复的专用授权入口。

**已定稿（2026-12-08）**：`OPEN-003` → `DEC-006`（token 轮转，撤销状态存 PG，不用 Redis 黑名单）；`OPEN-009` → `DEC-007`（refresh 走 HttpOnly Cookie + CSRF）；`OPEN-011` → `DEC-008` `DEC-009`（V1 做基础 IAM + 5 个预置角色）。**P0 因此不需要为认证引入 Redis 依赖**，Redis 只服务数据面消息队列。

**已定稿（2026-12-14）**　`OPEN-004` → `DEC-020`。Processor 以短事务分批预留补偿时间，消费时另领租约。按[原始日志故障矩阵](TEST_PLAN.md#原始日志故障矩阵)在 P3、P4、P5 留证。仅设计完成。

**已定稿（2026-12-14）**　`OPEN-005` → [DEC-023](ARCHITECTURE.md#syslog-输出契约)。V1 用 RFC 5424 承载受控 JSON。

**已定稿（2026-12-14）**　`OPEN-001` → [DEC-024](ARCHITECTURE.md#414-入站端点归属)。P2 登记独立端点，P3 在写入前复核来源和归属。

**已定稿（2026-12-15）**　`OPEN-002` → [DEC-025](ARCHITECTURE.md#原始日志批量写入)。Syslog 按端点小批量提交，Webhook 整请求提交，V1 不启用本地磁盘缓存。

**已定稿（2026-12-15）**　`OPEN-010` → [DEC-026](ARCHITECTURE.md#事件列表分页)。四类事件列表按时间和 ID 翻页，验收随 P3 至 P6 逐步补齐。剩余 3 项待决。

**已定稿（2026-12-16）**　`OPEN-006` → [DEC-027](ARCHITECTURE.md#设备模板绑定)。P4 建历史，P5 联验首次领取和重试。剩余 2 项待决。

**已定稿（2026-12-16）**　`OPEN-007` → [DEC-028](ARCHITECTURE.md#模板发布事务)。发布校验、数据库不可变保护和回滚边界已定。剩余 1 项待决。

**已定稿（2026-12-16）**　`OPEN-008` → [DEC-029](ARCHITECTURE.md#隔离终态与处置)。隔离区只读，授权维护处置不触发重新处理。

> 这是**设计空白清单，不是待办清单**。处理方式：选一个备选 → 在 `ARCHITECTURE.md`（或 `DATA_MODEL.md` / `API_SPEC.md`）的决策记录里新增 `DEC-00X` → 从 `OPEN` 表移除 → 同步受影响文档。

### 按任务查终审事项

开工时按当前阶段和任务号查下表，再到[终审清单](#跨模块联合终审)看对应编号的状态与验收条件。跨阶段事项在后续任务复验，实测结果记入 [TEST_PLAN](TEST_PLAN.md)，进度和证据链接回填原条目。表中编号仅作提醒，不代表方案已获批准，也无需在编码前清空全部事项。

| 阶段 | 在这些任务中核对 | 后续复验 |
|---|---|---|
| P0.6 | P0-05 / 06-A 查 01 测试库分权、10 测试收集。06 起查 15 工时，06-C 查 01 凭证交付、17 旧卷说明 | 07 验 01、15，P3 前落实 10，P1 收尾复估 15 |
| P1 | 进入阶段前查 02 换号重放、03 刷新、05 停用。P1-05、P1-16 至 P1-20 联调 02、03，P1-13 查 05，P1-21 前查 04 报告脱敏、17 浏览器测试文档 | P6 验 05，P8 验 04 |
| P2 | P2-01 前查 06 旧 Webhook 凭证，P2-04 核对轮换 | P3-03、P3-04 验 06 |
| P3 | 进入阶段前查 10，P3-02 前查 11 残帧，P3-03 前查 07 代理及依赖，P3-11 查 12 样例前置条件 | P4、P5 验 12，P5、P6 接入 07，P8 复验 |
| P4 | P4-08 查 12 模板发布与绑定 | P5 核对未绑定分支 |
| P5 | P5-02 查 07、12，P5-08 前查 13 隔离记录模板约束，P5-09 前查 09 租户积压指标 | P7 验 09，P8 验 07、12 |
| P6 | P6-01 前查 14 重试预算，P6-02 前查 08 换址凭证与外发字段，P6-03 查 08 运行时依赖，P6-05、P6-10 查 05 停用与清理 | 联调 07 全栈编排，P6-06 验 14，P6-07 验 08 |
| P7 | P7-01 前查 16 异步报告，P7-01、P7-02 查 09 租户统计 | P7-04 验 16，P7-05 验 09 |
| P8 | P8-02 前查 07、12，P8-03 查 11，P8-05 查 04、07，P8-07 查 12 | P8-09 对照原清单核实到期证据 |
| 文档维护 | 下次修订章程 G6 或 ADR-002 时查 17 冷启动引用与包管理器说明 | 关联章节分别核对，部分修正保留未完成状态 |

---

## 3. 阶段详情

每轮只推进一个已确认任务，完成定义见 `AGENTS.md` §4.4。可在同一任务内按职责分工，禁止并行启动其他任务。主代理统一复核、验证和备份，项目负责人负责最终验收。

### P0 工程初始化

**目标**：新机器按 README 能起服务、能跑测试。
**涉及文档**：README（快速开始/端口表）、ARCHITECTURE §10、`.env.example`

- [x] `P0-01` Git 仓库初始化、`.gitignore`（Python / Node / env / 数据卷）、分支约定（main + feature）
- [x] `P0-02` `backend/` FastAPI 骨架：`app/main.py`、`app/core/config.py`（Pydantic Settings）、`/healthz`、`/readyz`
- [x] `P0-03` SQLAlchemy 2 异步引擎 + session 依赖 + 基础模型基类（uuid/timestamptz 约定）
- [ ] `P0-04` Alembic 已初始化，`0001` 空基线可生成离线 SQL。按 [TC-DB-011~012](TEST_PLAN.md#独立迁移验证) 补真实空库往返、升级与降级失败分支、版本与资源回收证据。
- [x] `P0-05` Pytest 配置位于 `pyproject.toml`，已提供 HTTP 客户端和配置缓存夹具、pytest-cov 依赖。按 [DEC-017 / ADR-006](adr/ADR-006-test-database-isolation.md) 已在探活入口核对显式目标，已在一次性实例核验身份与权限，已验模式 A 基础回滚、主动提交、保存点恢复与越界保护，以及模式 B 提交与回滚对照、锁竞争与超时、并行隔离、反序重跑、清理归属与应用子进程中断恢复。[TC-DB-001～010](TEST_PLAN.md#数据库隔离验收) 与[单元和集成分层报告](TEST_PLAN.md#后端分层覆盖率)均已实测。
- [x] `P0-06` `deploy/docker-compose.yml`：postgres / redis / backend（含 healthcheck 与 volume）
- [x] `P0-07` `frontend/` Vite + Vue3 + TS + Element Plus + Pinia 骨架，登录页占位与路由守卫空壳
- [x] `P0-08` `.env.example` 全量环境变量 + 注释（密钥类标注"生产必须改"）
- [x] `P0-09` structlog 已注入 HTTP `request_id` 和 `trace_id`。[现有操作的字段过滤](TEST_PLAN.md#日志字段过滤验证)和[异常输入边界](TEST_PLAN.md#日志输入边界验证)已通过 JSON 与控制台单测。[探针安全详情](TEST_PLAN.md#就绪探针单元验证)、[请求 ID 校验](TEST_PLAN.md#请求编号验证)和[追踪隔离](TEST_PLAN.md#请求追踪隔离验证)已通过进程内测试。[通用 400 和 500 响应](TEST_PLAN.md#管理接口错误验证)已通过进程内测试。按 [DEC-018 / ADR-007](adr/ADR-007-safe-logging-and-errors.md) 已验证[过滤失败](TEST_PLAN.md#过滤失败验证)和[输出失败与标准日志](TEST_PLAN.md#日志输出验证)。[独立进程启停](TEST_PLAN.md#独立进程启停验证)和 [Uvicorn HTTP 访问与错误日志](TEST_PLAN.md#http-输出验证)已验，部署端口与代理留到 07。
- [x] `P0-10` collector / processor / dispatcher 三个目录的最小可运行入口（打印配置后退出，不实现业务逻辑）
- [x] `P0-11` `scripts/` 开发脚本（启动、迁移、造种子数据占位）。此项仅记录脚本入口交付，启动结果与失败退出按 06-C、07 验证。
- [x] `P0-12` 基础 CI 由 P0.5-06 落地，已验证 lint、前端类型检查、后端单测和前端构建，见 [TEST_PLAN §8.3](TEST_PLAN.md#83-ci)。

> **P0 不包含 Playwright**（`DEC-011`）。浏览器安装、`playwright.config.ts`、E2E job 全部落在 P1-21，P0 验收仍然只看"能起服务 + `pytest` 通过 + 迁移可用"。不要把 E2E 提前塞进 P0。
>
> **P0 执行记录（2026-12-08，详见 [P0_BASELINE.md](P0_BASELINE.md)）**：当时记录 P0-01 至 P0-11 完成，12 月 13 日复核后重新打开 04、05、09。实测：`pytest` 14 passed / 3 skipped（集成用例需真实 PG/Redis）；`ruff check` 与 `ruff format --check` 全通过；`uvicorn` 起服后 `/healthz` 200、`/readyz` 503（无依赖）、`/api/v1/tenants` 404；`python -m collector/processor/dispatcher --once` 均退出码 0；`npm run build` 成功；`alembic upgrade head --sql` 可离线生成 DDL。
> **未验证**：`docker compose up`（本机无 Docker）、对真实 PG 的 `upgrade`/`downgrade`、3 条集成测试。
> 2026-12-08 当日尚无 CI，后续执行结果见 P0.5。

**阶段收尾**：更新 README 快速开始与端口表（与 compose 一致）、ARCHITECTURE §10、DEVELOPMENT_PLAN 进度表。

---

### P0.5 开源门面与初期规范化（2026-12-10）

**目标**：不做业务功能，把"能被公开、能被验证、能有规矩"的基础补齐。方案与分档见 [OPEN_SOURCE_BASELINE.md](OPEN_SOURCE_BASELINE.md)。

- [x] `P0.5-01` `LICENSE`（MIT）+ `pyproject` / `package.json` 元数据（license / readme / authors / keywords / classifiers / urls）
- [x] `P0.5-02` `CONTRIBUTING.md`（环境、门禁、提交规范、PR 要求、会被拒的 PR 类型）
- [x] `P0.5-03` `SECURITY.md`（范围内/范围外、私下报告、响应预期、安全基线）
- [x] `P0.5-04` `CODE_OF_CONDUCT.md`
- [x] `P0.5-05` `CHANGELOG.md`（Keep a Changelog，0.1.0 / 0.2.0）
- [x] `P0.5-06` CI：`.github/workflows/ci.yml`（后端 ruff+pytest × Python 3.11/3.12/3.13；前端 typecheck/format/build）
- [x] `P0.5-07` Issue 模板（Bug / Feature）+ `config.yml`（禁用空白 issue）+ PR 模板
- [x] `P0.5-08` `docs/CONVENTIONS.md`（目录职责、文件/代码/DB/API 命名、分支与提交）
- [x] `P0.5-09` `scripts/check.sh`（本地门禁，包含本地隐私扫描，`--full` 增加前端构建）
- [x] `P0.5-10` 脚本执行位 `100755`、`.gitignore` 补密钥模式、空目录补 `.gitkeep`
- [x] `P0.5-11` compose `POSTGRES_PASSWORD` 改为必填，`.env.example` 去掉弱默认值
- [x] `P0.5-12` 分支 `master` → `main`（与 CI 触发分支一致）
- [x] `P0.5-13` 版本号 0.1.0 → 0.2.0（`pyproject` / `package.json` / `CHANGELOG`）

**推迟（不阻塞）**：覆盖率阈值（P5 后采集基线，P8-01 再定）、CODEOWNERS（有第二贡献者）、Dependabot（推送到 GitHub 后）、Release 流程（P5 后）、README 截图/GIF（P3/P5 有可演示链路后）。

**验收（已执行）**

```text
$ ./scripts/check.sh
[ OK ] ruff check / ruff format --check
[ OK ] pytest -m unit   → 14 passed, 3 deselected
[ OK ] vue-tsc --noEmit
[ OK ] prettier --check
门禁全部通过。
```

**后续核验（2026-12-13）**　GitHub Actions 的 PR #2 和合并后的 main 均通过，详见 [TEST_PLAN §8.3](TEST_PLAN.md#83-ci)。Compose 必填变量报错行为仍未验证。

---

### P0.6 基线整改与开发准备

本阶段跟踪 P0 遗留项及 P1 前需要确认的冲突。P0.6-04 调整各资源的验收时点，保留全部断言、产品范围和 V1 最终验收要求。

- [x] `P0.6-01` 校正进度、版本、决策索引和 CI 证据。区分历史记录、当前实现与未验证项，核对结果见 [TEST_PLAN §8.3](TEST_PLAN.md#83-ci)。
- [x] `P0.6-02` 按 [DEC-014 / ADR-003](adr/ADR-003-tenant-authorization-context.md) 定稿租户选择和服务端授权。见 [权限矩阵 §3.6](DATA_MODEL.md)、[逐接口范围与审计](API_SPEC.md) 和 [TEST_PLAN §3、§8.3](TEST_PLAN.md)。
- [x] `P0.6-03` 按 [DEC-015 / ADR-004](adr/ADR-004-sensitive-data-boundary.md) 定稿凭证传输、初始密码、Webhook 摘要和管理端预览。见 [API_SPEC](API_SPEC.md) 与 [TEST_PLAN §3.8、§8.3](TEST_PLAN.md)。
- [x] `P0.6-04` 已确认按资源分阶段验收，见 [14 条隔离用例的验收矩阵](TEST_PLAN.md#分阶段验收矩阵) 与 [静态核对记录](TEST_PLAN.md#83-ci)。P1 至 P7 逐阶段增加并回归，P8 全量复验。
- [x] `P0.6-05` 按 [DEC-016 / ADR-005](adr/ADR-005-account-lifecycle-and-audit.md) 对齐审计依赖、首次改密、锁定解锁和成员移除，登记 [TC-AUTH-041~060 及静态核对记录](TEST_PLAN.md#83-ci)。
- [x] `P0.6-06` 分项补齐 P0-05、09 及启动脚本失败分支。用隔离测试、脱敏测试、服务异常与超时验证实现，再回填原任务。落实日志与异常过滤，验证 `TC-SEC-001`。
  - **06-A 已完成**　[ADR-006](adr/ADR-006-test-database-isolation.md) 规定 A 常规事务、B 真实提交和 C 迁移验证。P0-05 的 [TC-DB-001](TEST_PLAN.md#81-后端pytest) 已验证探活建连前保护。TC-DB-002 在 Windows 临时实例实测 17 条通过。TC-DB-003 已在正常与异常退出后用新连接验证回滚。TC-DB-004 已验证两次会话提交均未结束外层事务。TC-DB-005 已验证主键冲突后只撤销保存点内的写入，同一会话可继续读写，退出无残留。TC-DB-006 已验证外层事务提前结束、另一连接有已提交或未提交的写入时，夹具报错且拒绝复用。TC-DB-007 已验证模式 B 两种操作顺序下第三条连接只看到已提交的标记。TC-DB-008 已验证同一主键的插入在锁释放后继续，等待超时后整笔回滚，无残留写入或锁。TC-DB-009 已验证两个进程用相同业务键并行运行，数据互不可见，独立回收和反序重跑通过。TC-DB-010 已验证同名冲突、改名、连接占用、登记变更、删除前后断连和应用子进程中断。两层报告均覆盖四个目录的 21 个文件，已核对缺行与 XML。模式 C 和三条联合探活归 07。
  - **06-B 日志与异常处理 · 11/11 项通过**　按[验收矩阵](TEST_PLAN.md#日志与异常安全验收)已验 `TC-SEC-001` 和 `TC-LOG-001~010`。四个进程的启停和 Uvicorn 的正常、未匹配、解析失败及中断输出均有记录，已回填 P0-09。部署与真实依赖按 07 另验。
  - **06-C 已完成 · 10/10 项通过**　[参数和工具](TEST_PLAN.md#启动预检验证)、[凭证配置](TEST_PLAN.md#开发凭证验证)通过 TC-DEV-001～003，[容器健康](TEST_PLAN.md#容器健康验证)通过 005、006。按 [ADR-008](adr/ADR-008-development-startup.md) 和[开发启动验收](TEST_PLAN.md#开发启动验收)，已通过 004、007、008 的[分阶段启动、时限和 API 就绪验证](TEST_PLAN.md#分阶段启动验证)。009、010 通过[资源归属和中断恢复验证](TEST_PLAN.md#资源与中断验证)。与 A、B 的分项记录一起核对后完成 06。进入 07 前安排部署入门，核对 WSL2、Docker 与 Compose，讲清镜像、容器、端口和数据卷，再验证服务启停。宿主机无需另装常驻 PostgreSQL 服务。
- [ ] `P0.6-07` **设计已确认，未执行。** 先在同一候选版本复验 06 的证据，再按[真实环境验收流程](TEST_PLAN.md#真实环境验收流程)逐项执行。
  - 在独立环境完成 `TC-DEV-011~018` 的配置、构建、两种启动模式、冷启动计时、故障恢复和分平台核验。用 `TC-DB-011~012` 验证真实 PG 迁移与失败处理。
  - 按 `TC-ENV-001~006` 核实宿主机与容器的真实目标及分权、原有三条探活、真实 HTTP、Vite 代理正反对照和回收，按 `TC-LOG-011` 补验真实依赖故障与恢复。
  - 使用[验收记录模板](TEST_PLAN.md#真实环境验收记录模板)记录命令、脱敏输出、未通过项和复测结果。按实际证据回填 P0-04、[P0_BASELINE §6](P0_BASELINE.md) 与本表。Linux 核心流程单独通过时，保留未验证的平台和未完成的整项。

**收尾依据**　逐项链接已确认的契约或实际执行记录，复核 P0 遗留项与 P1 前置条件，按 AGENTS §6 进行阶段收尾。

---

### 租户隔离的阶段验收规则（P1 至 P8）

下列阶段验收行以三位数字引用 `TC-TEN`。每次收尾都要通过[验收矩阵](TEST_PLAN.md#分阶段验收矩阵)中本期新增分支和所有往期分支，以真实环境结果为准。每阶段还须通过原有验收项。到期分支缺依赖、未执行、跳过或失败，均阻塞进入下一阶段。

P0-05 的数据库隔离与覆盖率报告、P0-09 的日志保护已验。P1 前仍须完成 P0.6-07 真实环境验证。P1 的审计依赖顺序见下方 P1 任务。没有可验证的审计记录，P1 的 007 不得通过。

**P1 启动时检查**　[现有 P0 探针测试](../backend/tests/unit/test_health.py)要求 `GET /api/v1/tenants` 返回 404，[配置测试](../backend/tests/unit/test_config.py)要求 ORM 元数据无业务表。注册业务路由或模型前，单独确认如何保留 P0 基线证据并验证 P1 的实际授权与表结构，同步调整代理对照预期。P0 的 404 不能计为越权测试通过，禁止直接删除或跳过原测试。

### P1 认证、租户与权限

**目标**　不同租户用户无法越权读写资源。认证与授权按 `DEC-006` 至 `DEC-011`、`DEC-014` 至 `DEC-016` 落地。
**涉及文档**：API_SPEC §1.6 §1.7 §2 §3、DATA_MODEL §3 §4、ARCHITECTURE §3 §9、TEST_PLAN `TC-AUTH` `TC-TEN` §7.1、[ADR-001](../docs/adr/ADR-001-refresh-single-flight.md)、`learning-notes/004`、[ADR-003](adr/ADR-003-tenant-authorization-context.md)、[ADR-004](adr/ADR-004-sensitive-data-boundary.md)、[ADR-005](adr/ADR-005-account-lifecycle-and-audit.md)、TEST_PLAN §3.8

**实施顺序**　编号保持不变。先走 `P1-01 → P1-15 → P1-03`，登录接入还需 P1-02 的角色与管理员数据。先独立验证审计写入，再随各业务操作复验。P1-03 与 P1-04 至 08 联调后才能验收登录。管理端审计查询留在 P7。

- [ ] `P1-01` 先建 `users`、`tenants`，再按外键依赖迁移 `roles`、`permissions`、`user_roles`、`role_permissions`、`tenant_members`、`refresh_tokens`、`audit_logs`。覆盖改密标记、认证版本、锁定约束、撤销原因和有效成员部分唯一索引、同用户同族双向外键、清理审计与到期索引，见 DATA_MODEL §3、§4、§9
- [ ] `P1-02` 种子数据：5 个预置角色（`DEC-009`、`DEC-014`）+ 权限字典 + 角色权限映射（DATA_MODEL §3.6）；首个平台管理员由部署脚本创建，首次登录须改密，按 `TC-AUTH-033` 核验完整映射
- [ ] `P1-03` Argon2id 登录，按改密标记区分普通与受限会话。连续第 5 次密码错误先提交锁定、撤销与 `auth.login` 审计，再返回 401。验证 `TC-AUTH-042~045`
- [ ] `P1-04` 签发 15 分钟 Access Token（不放 Cookie）。逐请求核对用途、账户状态和认证版本，执行受限白名单，覆盖 `TC-AUTH-046/055`
- [ ] `P1-05` Refresh Token 全链路：随机串生成 → 存 SHA-256 → Cookie 下发（HttpOnly/SameSite=Lax/Path/配置化 Secure）→ 轮转（旧 token 置 `rotated`）→ 登出撤销。仅普通会话可刷新，按用户行、令牌行顺序加锁，复验 `TC-AUTH-054`
- [ ] `P1-06` 重放检测：命中已 `rotated` 的 token → 吊销整个 `family_id` + `REFRESH_TOKEN_REUSED` + 审计 `auth.refresh_replay`
- [ ] `P1-07` 本人改密、管理员重置、禁用、锁定时递增认证版本并撤销全部有效 refresh，保留轮转历史。验证 `TC-AUTH-048~050/054`
- [ ] `P1-08` CSRF 防护：Origin/Referer 校验 + 双提交 `csrf_token`，仅作用于 `/auth/refresh` `/auth/logout`
- [ ] `P1-09` 用户管理：创建/改资料/禁用启用/重置密码/平台角色授予；最后管理员保护（`LAST_ADMIN_PROTECTED`）。管理员提交初始或重置密码，无回显。与 P1-03 至 08 合验 `TC-SEC-002~005`。实现平台解锁与无可用管理员时的受控恢复，验证 `TC-AUTH-049~053`。联合 `TC-LOG-012` 核对响应和日志
- [ ] `P1-10` 租户成员管理：添加/改角色/移除，审计含 from/to 角色。保留移除时间与操作人，重加用新 ID 与显式角色。验证 `TC-AUTH-056~058`
- [ ] `P1-11` 按 API_SPEC §1.6 从身份与当前授权关系生成请求级上下文。校验路径、查询、资源归属，拒绝请求体声明。验证成员变更后的新请求及并发在途写入的事务边界，敏感写入与撤权串行复核
- [ ] `P1-12` `require_permission(...)` 按目标重算 RBAC，禁用并集授权。区分平台权限、租户权限、停用只读与越权响应，覆盖 `TC-AUTH-034~038`
- [ ] `P1-13` 租户 CRUD + 停用（软停用、审计）
- [ ] `P1-14` 普通 `/auth/me` 返回权限与可访问租户，受限时只返本人最小信息。实现 `/auth/change-password`、`/auth/logout-all`，改密后重新登录，覆盖 `TC-AUTH-046~048`
- [ ] `P1-15` 在 P1-03 前完成审计写入。先用真实 PG 查库验证成功和拒绝审计（`TC-AUTH-041`），接入业务后复验回滚、失败审计和依赖故障（`TC-AUTH-044`）。用 `TC-LOG-013` 区分运行日志与审计写入失败
- [ ] `P1-16` 前端：登录页（access 存内存、仅普通 access 过期静默刷新、刷新失败跳登录）、强制改密与平台解锁、租户列表/详情、成员与角色管理页、菜单按权限渲染。按标签独立选择租户，缓存隔离，覆盖 `TC-AUTH-039`
- [ ] `P1-17` 前端：Cookie/CSRF 适配（读取 `csrf_token` 注入请求头），区分开发 HTTP 与生产 HTTPS 配置
- [ ] `P1-18` 用真实租户与成员验证 001、005、007，完成 006 的成员查询和 008 的租户停用分支。补齐授权成功对照、审计与拒写复查，按 TEST_PLAN §3.2 留证
- [ ] `P1-19` 前端统一认证请求层：`session.ts`（内存态 + `generation`）/ `refresh.ts`（L1 单飞 + 取锁 + 复核 + 重放一次）/ `http.ts`（Bearer 与 CSRF 注入、401 拦截）。区分过期、撤销和旧密码错误，改密后清空各标签会话并丢弃迟到响应
- [ ] `P1-20` 跨标签协调层：`coordinator.ts`（Web Locks 互斥 + 世代复核）+ `channel.ts`（BroadcastChannel 广播刷新结果/登出）+ **降级实现**（无 Web Locks 的软锁、无 BC 的仅抖动），运行时输出能力探测结果
- [ ] `P1-21` Playwright 落地（`DEC-011` / [ADR-002](adr/ADR-002-playwright-browser-e2e.md)）：`@playwright/test` + `install chromium`、`playwright.config.ts`（仅 `chromium` project、`webServer` 托管前端、`trace: 'on-first-retry'`）、首批 `TC-AUTH-026~030`（**同一 `browserContext` 多 `page`**）、CI `frontend-e2e` job（浏览器缓存 + 失败上传报告）；Vitest 覆盖世代复核与重试上限，补充 `TC-AUTH-040` 验证多标签选择互不干扰。失败原件受限留存，验证 `TC-SEC-014~016` 的 P1 部分。Vitest 验证 `TC-AUTH-059`，Chromium 验证 `TC-AUTH-060`
- [ ] `P1-22` 在 P1-01、05、06、15 后落实[整族清理](DATA_MODEL.md#清理顺序)和[维护授权](../scripts/README.md#保留期维护)，通过 `TC-AUTH-061~063`。审计失败、锁冲突和大族不得部分删除

**验收**：P1-18 的租户与成员读写均有合法对照，显式租户越权返回 403，不可见成员 ID 返回 404。refresh 轮转、重放吊销、改密后旧会话失效、CSRF 拦截均有测试实证。**同标签与跨标签并发刷新各只产生一次刷新请求**（`TC-AUTH-023/026`）。本期新增隔离分支为 001、005、006、007、008。 账户生命周期还须通过 `TC-AUTH-041~063`，留存审计与事务证据、受控恢复演练和多标签结果。

---

### P2 设备与接入配置

- [ ] `P2-01` 迁移：`devices` `device_endpoints` `ingestion_configs`（含复合 FK）。按 DEC-024 落实端口、分帧与设备协议约束，为 HTTP 路径凭证摘要建立唯一与状态约束，补批量条数范围 CHECK
- [ ] `P2-02` 设备登记、读取、更新 + 启用/停用 + 来源白名单
- [ ] `P2-03` 按 DEC-024 从部署许可集合分配端口，支持显式指定。原子登记设备、端点、接入配置和审计，验证并发冲突、耗尽与回滚
- [ ] `P2-04` 接入配置写入（开关、限流、批量参数）。支持只写 `pathToken` 与原子替换，核对 `TC-SEC-006`。按 DEC-025 校验 `batchSize`，与 P2-06 验 TC-COL-025
- [ ] `P2-05` 设备健康视图（`/devices/{deviceId}/health`，数据来自 raw_events 聚合；P3 前可返回空结构并标注）
- [ ] `P2-06` 前端：设备列表/详情、接入配置表单（含端口冲突、登记状态与启用状态提示）

**验收**：能在租户下登记设备并配置 Syslog TCP/UDP 端点，端口冲突被拦截。核对[端点归属验收](TEST_PLAN.md#端点归属验收) TC-COL-015~018。本期新增隔离分支为 002、003、006、008。

---

### P3 Collector 与原始日志

**目标**：发一条日志，库里能查到原始记录。
**涉及文档**：ARCHITECTURE §4.1、API_SPEC §6 与 §9.1

- [ ] `P3-01` UDP listener（长度上限、丢弃计数、来源地址采集）
- [ ] `P3-02` TCP listener + framing（newline / octet-counting、残留缓冲、连接上限、空闲超时）
- [ ] `P3-03` HTTP Webhook（path token、体大小上限、限流、202 语义）。摘要查找及日志保护，覆盖 `TC-SEC-007~008`。实际代理与 Collector 同验 `TC-LOG-014`
- [ ] `P3-04` 按 DEC-024 识别接收端点，检查白名单和开关。未知来源只计数，核对长连接、共享出口及代理边界。与 P3-06 联验 TC-COL-019~024
- [ ] `P3-05` 按 DEC-025 统一限制条数和原始字节数，分端点凑批，处理超载与限时退出
- [ ] `P3-06` Raw Event Writer 按 [DEC-025](ARCHITECTURE.md#原始日志批量写入) 写入 Syslog 小批或完整 Webhook 请求，联验[批量写入用例](TEST_PLAN.md#批量写入验收) TC-COL-026~036。落实 `raw_events` 和 `raw_event_payloads` 同批迁移、租户关联、清理标记和索引，T1 锁内复核端点及原始来源，双写原子性见 `TC-RET-001`。按 [DEC-020](DATA_MODEL.md#处理状态约束) 建立处理状态、调度、租约、代次、错误字段、部分索引、DEC-026 的原始日志分页索引并引用 P2-01 的设备与端点复合键，T1 提交后才允许入队或确认接收
- [ ] `P3-07` 提交确认后首次 XADD，失败计数并保留补偿时间，成功后单调回写 `enqueued_at`。先验 F01–F04 与 F13 的 T1 部分，P5 再验证恢复。P3-09 核对处理状态与错误字段
- [ ] `P3-08` Collector 指标（批次条数、等待时长、队列条数和字节数、拒收与丢弃等，见 ARCHITECTURE §8.1）
- [ ] `P3-09` 查询接口：`GET /raw-events`、`GET /raw-events/{rawEventId}`。脱敏预览与可见范围内搜索，覆盖 `TC-SEC-009~010`，联同 P3-10 验证 `TC-RET-002` 的到期查询及展示。落实 [DEC-026](API_SPEC.md#事件游标契约) 的逐页授权、签名密钥交付与轮换、过期处理和安全搜索。与 P3-06 联验[分页验收](TEST_PLAN.md#事件分页验收)的原始日志分支
- [ ] `P3-10` 前端：原始日志查询页（列表 + 详情，含上一页、下一页、刷新与迟到响应处理）
- [ ] `P3-11` `sample-data/` 日志生成器（可配置速率、多设备、可注入坏数据）

**验收**：生成器发 N 条符合接入条件的日志，DB 中 `raw_events` 计数一致（UDP 允许有明确记录的丢弃）；超长/半包/粘包场景行为符合设计。另验拒收无写入、无入队及计数证据。覆盖停机尾批、整批回滚及部分通知失败，补偿恢复分支延续到 P5。本期新增隔离分支为 002、006、008、009、010、013。

---

### P4 解析引擎与模板

- [ ] `P4-01` 按 [DEC-027](DATA_MODEL.md#设备绑定历史) 迁移 `parser_templates`、`parser_template_versions`、`device_parser_bindings`，为已有 `raw_events` 增加可空引用和复合外键。验证 TC-BIND-001，P2、P3 不依赖 P4 表。按[版本保护](DATA_MODEL.md#模板版本保护)建发布人外键、检查约束、部分唯一索引和两表触发器。分离迁移与运行身份，验证 [TC-PUB-001~004](TEST_PLAN.md#模板发布验收)
- [ ] `P4-02` Parser 协议与错误模型（`ParseError` 带 stage/code/detail）
- [ ] `P4-03` JSON Parser + KV Parser + 基础 Syslog Parser
- [ ] `P4-04` 字段映射与类型转换（含默认值、`event_data` 保留未映射字段）
- [ ] `P4-05` Schema 校验（必填、类型、枚举）
- [ ] `P4-06` 模板创建、查询与草稿创建。固定模板归属和解析类型，锁主行分配版本号，修改另存新版本并返回版本行 UUID。发布人和创建人分开展示，联验 TC-PAR-012、TC-PUB-002~004
- [ ] `P4-07` 模板试解析四段结构（输入来源标记、解析、映射、错误），不回显样例，按 `TC-PAR-011`、`TC-SEC-011` 和 `TC-LOG-015` 的试解析分支验证，与发布校验对照 TC-PUB-005
- [ ] `P4-08` 发布、查询绑定历史、切换与回滚，含锁内复核和同事务审计。验证 [TC-BIND-002~006](TEST_PLAN.md#设备绑定验收) 和 TC-TEN-004、011。按 DEC-028 校验已保存草稿并原子发布，验证 TC-PUB-005~010、012 的管理面分支
- [ ] `P4-09` 前端：模板列表、编辑器、测试器（最重要页面）。本地展示样例并验证切换清理，完成 `TC-SEC-014~015`。绑定选择与冲突刷新验证 TC-BIND-007，发布交互验证 TC-PUB-011
- [ ] `P4-10` `normalized_events` 迁移、写入与标准事件列表和详情查询（`UNIQUE(raw_event_id)` 幂等，投递记录关联在 P6 补验）。验证时间兜底值可完整写入、原始设备关联与 T3 成功分支的原子性，以合成记录验证 TC-RET-003 标准分支查询，P5 联验失效领取与 ACK。按 DEC-022 增加路由时间、目标数、未路由索引和初始汇总，P6-01 联验。按 DEC-026 建标准事件索引并按事件时间翻页。用固定绑定验证标准结果的模板和版本，P5 联验 TC-BIND-012
- [ ] `P4-11` 前端完成标准事件查询页和详情，依赖 P3-10、P4-10。按事件时间翻页，P6-06 就绪后复验投递状态筛选和汇总

**验收**：同一条原始日志，用指定模板版本能生成可验证标准事件，且事件里记录该版本号。本期新增隔离分支为 002、004、006、008、009、010、011、013。

---

### P5 消息处理可靠性（技术核心）

**先读**　[三分钟入门](learning-notes/002-redis-streams-reliability.md#三分钟入门) → [DEC-020](ARCHITECTURE.md#处理事务与确认) → [故障矩阵](TEST_PLAN.md#原始日志故障矩阵)。实现依赖 P3-06、07 和 P4-10。先准备隔离表与结果约束，再联调消费、回收、重试和确认。

- [ ] `P5-01` Streams 封装模块（生产/消费/ACK/claim，业务代码不散落 redis 命令）
- [ ] `P5-02` Consumer Group 消费循环（批量读、并发受控、优雅退出）。T2 领取、续租和有界退出，T3 持锁复核归属、代次及有效期，过期处理者禁止提交。按 DEC-027 选版并加载规则，验证 TC-BIND-008~009。联验 TC-PUB-012 的进程重启与历史版本加载
- [ ] `P5-03` Pending 消息认领（`XAUTOCLAIM`、空闲阈值、认领上限）。验证 Pending 与处理资格分别恢复、重复消息逐条确认
- [ ] `P5-04` 按 DEC-020 实现补投与到期回收，分批 `FOR UPDATE SKIP LOCKED`，先提交下次扫描时间再 XADD。故障恢复不依赖全局 advisory lock。补验 TC-COL-034~036 的恢复分支。联验 TC-BIND-010 的崩溃、重领与缓存
- [ ] `P5-05` 幂等提交与 ACK。复核结果唯一、终态及归属一致，唯一冲突先回滚，提交结果未知时查证。覆盖迟到写、同租户设备错配与跨租户拒写
- [ ] `P5-06` 错误分类函数 `classify_error`（唯一判定入口）
- [ ] `P5-07` 有限退避、最后一次崩溃回收及处理死信。人工恢复须先落实专用授权入口、审计和并发复核，授权未定前阻塞恢复实现。不得复用投递重试权限。验证 TC-MQ-028、034 和 TC-BIND-011、013
- [ ] `P5-08` `quarantined_events` 迁移、写入与查询接口。完成隔离详情的 `TC-SEC-010`，并验证 `TC-LOG-015` 的隔离与重试分支。增加当前隔离结果唯一和原始记录复合外键，验证隔离与原始终态同事务。与 P5-07 联验 TC-RET-003~005，先用合成到期数据检查保护条件，P6-10 复验实际清理。按 DEC-026 建隔离索引并按失败时间翻页。联验 TC-BIND-012 的结果追溯与异常拒写。按 DEC-029 约束处置状态和时间，验证 [TC-QUA-001~003、005](TEST_PLAN.md#隔离区验收)
- [ ] `P5-09` Pending 与积压指标。区分处理中、逾期租约、等待补投、处理死信和下游投递死信，核对重复通知未虚增尝试次数
- [ ] `P5-10` 故障演练覆盖依赖不可用、消费者强杀、Redis 重启与重复投递（DR-01、DR-02、DR-03、DR-10、DR-06）。DR-05 下游 HTTP 故障由 P6 验证，P8 全量复验
- [ ] `P5-11` 前端完成只读隔离列表与详情，依赖 P3-10、P5-08。联验错误码、状态筛选、翻页与预览到期，执行 TC-QUA-004，P6-10 后复验实际处置

**验收**：消费者崩溃后消息被重新认领并处理完成；重复投递不产生第二条标准事件；Redis 短暂不可用后积压自动收敛。租户隔离补验 `TC-TEN` 的 002、006、008、009、010、013 分支。完成 `TC-QUA-001~005` 的隔离区验收。需通过 `TC-MQ-001~035`，逐项记录 F01–F20 的故障时点、库内结果、Pending 与 ACK 证据。

---

### P6 下游转发

**顺序**　从 P4-10 的标准事件和 P1-15 的审计能力开始。先建表、配置目标、准备 P6-09 模拟服务，再联调 HTTP、调度和重试。P6-04 按 [Syslog 验收](TEST_PLAN.md#syslog-输出验收)独立核对 TCP、UDP 和接收端解析。按[多目标投递验收](TEST_PLAN.md#多目标投递验收)留证。

- [ ] `P6-01` 迁移 `output_destinations`、`delivery_records` 和必需的 `delivery_attempts`，补齐版本、租约、计数、唯一与租户复合外键。执行迁移往返并验证 TC-DLV-024 的数据库分支。建 Syslog 格式和参数约束，验证 TC-DLV-027。按 DEC-026 建按创建时间与 ID 降序的列表索引
- [ ] `P6-02` 目标创建、查询、修改及凭证加解密（密钥来自环境变量，不进日志）。凭证只写，管理响应对凭证只给配置状态，每次有效变更更新目标版本，验证 `TC-SEC-012` 与 `TC-DLV-023`。联验 Syslog 配置、地址授权与协议切换，见 TC-DLV-027/032
- [ ] `P6-03` HTTP 输出，落实超时、稳定幂等键、分类和安全响应摘要。联合 P6-09 复验 TC-DLV-001~006、009、011~012、018、020
- [ ] `P6-04` 按 [DEC-023](ARCHITECTURE.md#syslog-输出契约) 实现 RFC 5424 与受控 JSON、TCP 字节计长及 UDP 单报发送，联验 TC-DLV-010、028~034。状态区分本地提交和对端确认。实现时同步更新 `dispatcher/__main__.py` 中格式待定的旧说明
- [ ] `P6-05` 按 [DEC-022](ARCHITECTURE.md#投递事务) 首次路由，逐目标限速、隔离并发、领取、提交和回收。核对汇总、配置变化与到期扫描，联验 TC-DLV-008、013~020、023。联合 P6-06、09 验证 TC-QUA-006 的禁止外发分支，P6-10 后复验
- [ ] `P6-06` 投递列表游标和尝试明细独立翻页，事件投递汇总，退避与死信、手动重试版本复核及审计。联验 TC-DLV-007、021~024、TC-TEN-008/014，与 P6-03、04、07 合验 TC-LOG-016
- [ ] `P6-07` 连通性测试接口（区分于真实投递，验证 TC-DLV-036）
- [ ] `P6-08` 前端：目标管理、投递记录、失败重试（危险操作二次确认）。联验列表与尝试明细独立翻页。展示各类目标数和版本变化，验证 TC-DLV-025、036，明确 Syslog 本地发送语义
- [ ] `P6-09` 按[样例设计](../sample-data/README.md#投递验收样例)准备三个可控目标和请求、生效计数，联合 P6-03、05、06 验证 DR-04、DR-05。为 P6-04 准备隔离的 TCP、UDP 接收验证和合成向量
- [ ] `P6-10` 复用 P1-22 的维护授权与审计，在 P3–P5 数据链、P6-01、05、06、09 就绪后实现[正文清理与关联链清理](DATA_MODEL.md#清理顺序)。落实并发锁序、消息窗口、延期告警和中断恢复，真实 PG、Redis 联验 [TC-RET-001~010](TEST_PLAN.md#数据保留验收)。联合 P6-04 验证 TC-DLV-035，合法清理正文后 Syslog 仍能重试。按 DEC-029 落实隔离放弃恢复的核准与清理，复验 TC-QUA-004、006，执行 TC-QUA-007~009

**验收**：停掉下游 → 产生失败记录并按退避重试 → 恢复后自动续投；耗尽预算进死信可手动重试。TC-DLV-001~025、027~036 和 DR-04/05 全部留证。租户隔离补验 `TC-TEN` 的 002、006、008、009、013、014 分支。复验 `TC-QUA-004` 并完成 `TC-QUA-006~009`。P6-10 清理与保护场景须有实测证据。

---

### P7 质量看板与报告

- [ ] `P7-01` 指标聚合查询（口径必须与 ARCHITECTURE §8.3 一致）。联合 P7-02 至 04 验证 TC-DLV-026，按目标创建投递记录的时间分组并对照报告统计时点。联合 P7-02 至 04 按处理完成时间验证 TC-QUA-010
- [ ] `P7-02` 实现 `/metrics/*` 四组接口和 `GET /audit-logs` 租户与平台范围查询。在本轮测试环境重新执行 P1、P6 操作产生审计记录，再验证查询隔离。落实独立审计到期维护，联合 P7-01、04 验证 TC-RET-011
- [ ] `P7-03` 前端数据质量看板（设备状态 / 接收量 / 解析成功率 / 隔离量 / 投递成功率）
- [ ] `P7-04` 接入验收报告（异步生成 + 导出），分别校验读取与导出、下载重验和审计（`TC-TEN-012`）。预览及导出过滤，验证 `TC-SEC-013`
- [ ] `P7-05` Prometheus 抓取配置 + Grafana 仪表盘 JSON（进 `deploy/`）
- [ ] `P7-06` 报告口径说明文案（分母、窗口、样本量）

**验收**：看板每个数字都能在数据库里用 SQL 复现；口径在页面上可见。租户隔离补验 `TC-TEN` 的 008、009、012、013、014 分支。隔离率须通过 `TC-QUA-010`。

---

### P8 测试、部署与演示

- [ ] `P8-01` 单元 + 集成测试补齐，分层复核覆盖率报告，依据 P5 后的核心链路基线确定门槛并记录依据
- [ ] `P8-02` 端到端测试脚本（TEST_PLAN §4 场景）
- [ ] `P8-03` 故障演练执行与报告（10 个剧本）
- [ ] `P8-04` 压测脚本 + 真实结果（含 P50/P95/P99、积压峰值与恢复时间）。对比逐条与默认小批，校准等待时间、内存预算和积压阈值。按 TC-PAGE-012 验证索引与深页查询计划
- [ ] `P8-05` 部署文档（端口、账号、备份、恢复、升级）。实测 HTTPS、代理日志与受限测试产物，复核 `TC-SEC-008/016`。在最终部署环境复验 `TC-LOG-014` 和端口映射、来源隔离 `TC-COL-024`
- [ ] `P8-06` 备份恢复实操验证（实际跑一次 restore）。复核到期和历史清理记录、会话失效与消费进度，验 TC-RET-012
- [ ] `P8-07` 演示数据 + 演示脚本（PRODUCT_PLAN §17 的 16 步）
- [ ] `P8-08` 架构图与"面试说明"（能用非 AI 语言讲清核心设计）
- [ ] `P8-09` V1 验收清单逐条核对（TEST_PLAN §7）。在完整环境重跑 `TC-TEN-001~014` 的全部资源分支、`TC-AUTH-039~040`、`TC-E2E-007`、`TC-AUTH-061~063`、`TC-RET-001~012`、`TC-COL-015~036`、`TC-DLV-001~036`、`TC-PAGE-001~012` 与 `TC-QUA-001~010`，附本次结果与证据位置

**验收**：干净环境部署成功并完整演示核心闭环。P8-09 全量复验通过，跨阶段用例不得以部分资源通过结案。

---

## 4. 全局任务（贯穿各阶段）

- [ ] `G-01` 按[每轮怎么学](learning-notes/README.md#每轮怎么学)提供场景导读、紧贴代码的教学注释、思考题和答案。每个模块完成时补齐对应笔记的八个问题和实测证据
- [ ] `G-02` 每轮有变更时按[每轮备份](CONVENTIONS.md#43-每轮备份)提交并核对远端，阶段结束再执行 `AGENTS.md` §6 收尾清单
- [ ] `G-03` 每次 Schema 变更同步 `DATA_MODEL.md` + 迁移版本号
- [ ] `G-04` 每次接口行为变更同步 `API_SPEC.md`
- [ ] `G-05` 决策记录（`DEC-00X`）在 `ARCHITECTURE.md` §11.2 持续累积

### 跨模块联合终审

**2026-12-16 · 基线 `cbc17e6` · 先看第 01 项。** 现有 11 项 `OPEN` 已定稿。联合复核另发现 1 项阻塞、8 项高风险、7 项中风险和 1 项低风险。第 01 项分权流程已定，仍待实现与实测。现在按默认编排启动，应用可能成功连库，却因使用初始化账号而无法通过权限验收。

**怎么用这张清单**　主代理汇总后端与数据、前端与接口、测试与运维三份只读复核，逐条回查证据。左列标注建议牵头角色及最迟处理节点。第 01 项已确认，未新增依赖。各项确认后先同步文档和任务，运行结果另在 [TEST_PLAN](TEST_PLAN.md) 留证。学员保留验收权。

**顺序**　P0-05、09 已完成。06-C 已处理终审 01 的凭证配置和 17 的旧卷说明，受控分支已验，07 复核实际资源与恢复。终审 10 已核对当前仅收集 backend，扩展仍待落实。15 尚无完整开发、学习和等待工时，不能用单测耗时估算排期。P1 前先定 02、03、05，接入浏览器 CI 前处理 04。后续按表中节点推进。P0-04 的补验和 P5-07 的专用恢复授权已在 §3 登记，不重复计数。P5-07 仍须在实现前明确操作入口、权限与审计，按 TC-MQ-034、TC-BIND-013 验证。

#### 阻塞当前验收路径

- [ ] **01 · 后端与运维 · 06-A 独立实例分权已验，06-C 配置预检已验，07 待办。** [Compose](../deploy/docker-compose.yml) 已分开应用与初始化配置。06-A 已按[角色表](adr/ADR-006-test-database-isolation.md#测试库分权)核验一次性环境，06-C [分离凭证](../deploy/README.md#测试环境的凭证交付)。07 依据 TC-ENV-001 在宿主机和容器复验，应用无建库及超级用户权限，错配时不写入、不迁移、不清理，原卷数据不变。

#### 高风险

| 待办与最迟节点 | 证据与失败场景 | 建议修改与验收 |
|---|---|---|
| ☐ 02 · 前后端 · P1-05、16 前 | [ADR-001](adr/ADR-001-refresh-single-flight.md) §3.3、§6 与 [前端](../frontend/README.md) 第 42、59 行。两个标签共用 Cookie，甲的旧请求遇到乙登录，保留原租户也可能以乙的身份重放 | 绑定发起账号和会话代次，换号时通知旧页失效，无法证明同一会话即取消。扩 TC-AUTH-039、040，双页同租户换号、延迟广播和迟到响应均不得造成错账号写入或显示 |
| ☐ 03 · 前后端 · P1-05、20 前 | ADR-001 §3.3、§5、§6 与 TC-AUTH-026、032 对断网重试的预期不同。锁释放不保证广播已到。[API §1.7、§2.3](API_SPEC.md) 只明确续发 refresh，第 6 天轮转后原 CSRF 仍可能在第 7 天过期 | 明确两枚 Cookie 的续期和清除。仅确认未发出时可再试，结果未知重新登录，保留严格重放检测。锁内复核共享完成状态并限时等候，补仅有 Web Locks 的分支。Chromium 验广播延迟仍只轮转一次、丢响应不重用旧值、第 8 天能正常刷新与退出 |
| ☐ 04 · 测试与运维 · P1-21 前 | [ADR-002](adr/ADR-002-playwright-browser-e2e.md) 第 93–110 行示例无条件上传整个浏览器报告，违反 TEST_PLAN §2 和 TC-SEC-016。当前基础 CI 未启用该作业 | 删除整目录上传示例，原件受限，只有核查通过的脱敏副本可发布。明确无重试时如何保留首次失败证据。用合成标记验证原件可查、未核验附件零上传 |
| ☐ 05 · 后端与数据 · P1-13 前 | API §3 只列停用。[架构 §6.6、§6.7](ARCHITECTURE.md#投递事务) 停用后禁止新建投递及领取，未路由、待发、退避又阻止删链，可能永久积压 | 定义停用时各状态的冻结及独立授权收尾路径，保留在途真实结果，不伪造成功或零目标。扩 TC-TEN-008、TC-DLV-023、TC-RET-007，分别验停用先提交、领取先提交、到期核准和无授权延期 |
| ☐ 06 · 后端与数据 · P2-01 前 | [端点契约](API_SPEC.md#41-接入端点管理) 要求旧 Webhook 凭证失效，[模型 §5.2](DATA_MODEL.md#端点约束) 只保留新摘要。旧值若被另一端点重新登记，共用出口的迟到请求可能归错设备 | 建议原子登记退役摘要并限制访问，明确保留范围及代价。TC-SEC-006、007 和 TC-COL-022 验当前值幂等、同端点回退、跨端点复用、并发与回滚，旧请求不得新增记录 |
| ☐ 07 · 运维 · P3-03 前启动 | TC-SEC-008、TC-LOG-014 在 P3 要真实 HTTPS 代理。[目标拓扑](ARCHITECTURE.md#10-部署拓扑) 有 Nginx，[依赖表](DEPENDENCIES.md) §4 未登记。[现有编排](../deploy/README.md) 仅三项服务，P8-02 已依赖全栈 | 先确认代理依赖并登记。P3 安排真实代理和 Collector，P5、P6 逐步接入处理、投递，P8-02 前从干净环境起全栈。验明文直连受阻、代理先拒请求也不泄密、端口和就绪探针一致 |
| ☐ 08 · 后端与投递 · P6-02 前 | API §7 允许空密钥沿用，只明确跨协议清除。同为 HTTP 时换址可能沿用旧密钥。架构 §4.4 仅细定 Syslog 外发字段，模型 §7.2 保存未映射输入 | HTTP 换址须重新核准并清除或重录凭证，测试与实发共用地址和字段限制，明确是否依赖正文。扩 TC-SEC-012、TC-DLV-023、036，用两个合成接收端证明旧密钥、原文和未批准字段均未转送，正文到期后的重试行为明确 |
| ☐ 09 · 数据与运维 · P5-09 前 | API §8 向租户展示 Pending。[架构 §8.1](ARCHITECTURE.md#81-指标清单prometheus) 是进程级指标，§10 只画出抓取 backend、Collector。共享消费组总数无法直接按租户用 SQL 复现，还可能暴露他租户活动 | 建议租户积压按 PostgreSQL 归属、时间窗与快照计算，Redis Pending 限受控运维视图，补 Processor、Dispatcher 的指标来源。TC-MET-001、004 验仅乙有积压时甲的读数不变，运维侧仍能观察异常 |

#### 中风险

| 待办与最迟节点 | 证据与失败场景 | 建议修改与验收 |
|---|---|---|
| ☐ 10 · 测试 · 06-A 规划，P3 前落实 | TEST_PLAN §1、§8.1 约定分模块测试，[Pytest 配置](../pyproject.toml) 第 75 行只收集 backend。[本地检查](../scripts/check.sh) 与 [CI](../.github/workflows/ci.yml) 都依赖默认收集 | 随模块启用扩充测试路径。按层比对 `--collect-only` 的模块和用例标识，故意漏收一个到期模块须能检出。覆盖率列出包名不能证明该包的测试已运行 |
| ☐ 11 · Collector · P3-02 前 | 架构 §4.1.1 给出多种残帧、超长策略，[学习笔记 001](learning-notes/001-asyncio-tcp-framing.md) 已把旧稿的残帧不落库标为候选，DR-08 却把无换行直接判为解析隔离 | 建议残帧和超长拒收计数，无法确认边界时断开。TC-COL-006、007 和 DR-07、08 区分两种分帧、断连、超限与完整但业务无效的消息，只有最后一类进入解析隔离 |
| ☐ 12 · 测试 · P3 样例起，P8-02 前联验 | [TC-E2E-001](TEST_PLAN.md#4-端到端场景-tc-e2e) 未明确绑定，按 TC-BIND-011 无绑定会进入处理死信。[演示](PRODUCT_PLAN.md) §17 选择模板后直接发日志，缺设备及接入双开关 | 共用准备步骤，核对端点与来源、发布绑定、启用设备及接入后再发。三组对照分别应为标准化成功、未绑定进处理死信、未开启不落库 |
| ☐ 13 · 数据 · P5-08 前 | 模型 §7.3 允许隔离结果的模板 ID、版本为空，DEC-027 与 TC-BIND-012 依赖两者追溯。设计要求写入时复核，表约束仍允许单列缺失 | 评估两列均非空并复核固定绑定，先查历史兼容性。TC-QUA-001、005 验迁移往返及缺失、错配拒写，异常既有结果不确认消息 |
| ☐ 14 · 投递 · P6-01 前 | 模型 §8.1–8.3 保留版本号，未保存旧重试参数。架构 §6.7 要按剩余预算回收。旧尝试在途时修改次数上限，再超时，原预算无法复算 | 明确版本变更与退避的判定顺序。建议保留原尝试证据，版本不符停止自动调度，人工复核后再恢复。TC-DLV-016、017、023 验变更后超时、租约回收及迟到成功，禁止套用新预算回算旧尝试 |
| ☐ 15 · 技术负责人 · P0.6-06 收尾前 | [产品 §16](PRODUCT_PLAN.md) 建议 8–10 周，P1–P8 尚有 86 项，另需给逐期回归和学习预留时间。按该窗口粗算每周约 9–11 项，任务大小差异大，缺少可用于排期的实测工时 | 先记录 06-A、B、C 及 07 的开发、学习、返工和环境等待时间，P1 结束复估剩余阶段。按[章程 §4](PROJECT_CHARTER.md)保留 P1、P3、P5 深度和 P8 演练，超预算先调工期，范围变更另确认 |
| ☐ 16 · 后端与前端 · P7-01 前 | P7-04、API §8 要异步报告，架构 §3、模型 §9.2 却将任务表列为可选。只读用户不能创建报告，只有按 ID 读取，缺发现或交接步骤 | 明确任务归属、快照、重启恢复、失效和授权交接。TC-TEN-012、TC-E2E-008 验生成中重启、另一授权用户取得报告、撤权后下载被拒、统计时点可复核 |

#### 低风险

- [ ] **17 · 文档维护 · 对应章节下次修订时。** 已校正 [README](../README.md) 与 [P0 记录](P0_BASELINE.md) 的占位值说明，06-C 已校正模板的旧卷说明。章程 G6 指向不存在的 AGENTS §7，改指 §1 与 INDEX §2.2。ADR-002 已按 DEC-012 对齐 npm、同步启动入口并区分文档与决策状态。以新工作区按入口走读验证。

**核对范围与限制**　基线扫描 45 份 Markdown，检查本地链接及锚点、表格、JSON 示例、123 个任务、69 个接口方法与路径、341 个用例和 10 个演练编号。25 个直接依赖名称在登记表可找到，未核验许可证、传递依赖安全或实际安装。上轮 GitHub 提示默认分支有两项中危依赖告警，应先复查告警对应的版本和影响范围，不能直接推定本分支受影响。第 08 项还需核实 P6-03 异步 HTTP 客户端的运行时来源。当前 httpx 仅列入开发依赖，须用不装开发依赖的镜像验证。以上为静态审计，未执行真实环境、故障或性能验收。

---

## 5. 变更日志

> 追加式，最新在上。每条含日期、内容、影响文档。

| 日期 | 内容 | 影响文档 |
|---|---|---|
| 2026-12-27 | 第 49 轮 TC-DEV-009、010 受控通过，06-C 完成 10/10。复核 A、B、C 分项证据，P0.6-06 完成，进度 6/7。独立评审后补查共享卷、网络端点与存储变化。开工至全量回归约 12 分钟，未计后续文档、学习与提交。07 尚未执行 | 启动脚本、Compose、测试、第二十六课、部署与验收文档、索引 |
| 2026-12-27 | 第 48 轮 TC-DEV-004、007、008 受控通过，06-C 进度 8/10，P0.6 仍为 5/7。独立评审后保护启动入口、响应头和孤立容器。开工至回归约 11 分钟，未计后续文档、学习与提交。真实部署待验 | 启动流程、就绪探测、时限、测试、部署文档、第二十五课与索引 |
| 2026-12-27 | 第 47 轮 TC-DEV-005、006 通过，06-C 进度 5/10。独立评审后补测非标准 JSON 数值。开工至全量回归约 5 分钟，未计后续文档、学习和提交。真实 Docker、完整阶段时限和 API 就绪仍待验 | 启动脚本、容器健康检查、受控测试、验收记录、第二十四课与索引 |
| 2026-12-27 | 第 46 轮通过 TC-DEV-001、002。06-C 进度 3/10，P0.6 仍为 5/7。独立评审后复现并修正 CDPATH 选错工作区的问题。开工至默认测试复验约 8 分钟，未计后续文档、学习和提交。真实 Docker 待验 | 启动脚本、工具检查、受控测试、验收记录、第二十三课与索引 |
| 2026-12-26 | 第 45 轮完成 06-C 凭证分离，TC-DEV-003 受控通过，P0.6 仍为 5/7。独立安全评审后补测编码角色、隐式密码、截断和配置覆盖。终审 01 仍待实际授权，17 余项按对应文档修订。10 收集 286 个后端节点，15 记录开工至复验约 16 分钟，未计文档、学习和提交 | 应用配置、Compose、迁移入口、开发脚本、构建规则、测试、部署与安全文档、第二十二课和索引 |
| 2026-12-26 | 第 44 轮通过 TC-LOG-010。06-B 达到 11/11，P0-09 已完成，P0.6 保持 5/7。独立安全与测试评审后补验生命周期关闭、自定义级别和固定错误输出。终审 10 核对 244 个后端节点，15 记录开工至复验约 8 分钟，未计文档、学习与提交 | backend、日志与安全文档、测试计划、部署说明、第二十一课、索引及门面文档 |
| 2026-12-24 | 第 43 轮通过 TC-LOG-009，06-B 进至 10/11，P0.6 保持 5/7。独立安全与测试只读评审后，将日志级别预检限定在应用入口，补验异步日志移交失败。终审 10 核对 238 个后端节点，15 记录开工至测试复验约 10 分钟，未计文档、学习与提交 | 四进程入口、日志、测试、安全文档、依赖登记、第二十课及门面文档 |
| 2026-12-24 | 第 42 轮后教学修订。先重写 17～19 课，再完成 1～16 课和 001、002、003、004、009 共五篇专题，本次授权范围无剩余。G-01 持续执行。第 43 轮仍从 TC-LOG-009 开始，P0.6 为 5/7，06-B 为 9/11。未变更源码或验收结论 | AGENTS、学习笔记、贡献指南、开源基线、开发计划、索引与 CHANGELOG |
| 2026-12-24 | 第 42 轮通过 TC-LOG-008，06-B 从 8/11 到 9/11，P0.6 保持 5/7。修复标准日志泄漏及写入异常外传，按独立评审补验子日志器、重入和自定义级别。终审 10 核对 204 个后端节点，15 记录开工至单元复验约 8 分钟，未计文档、学习与提交 | backend、测试与日志安全文档、依赖登记、学习目录、开发计划、索引与 CHANGELOG |
| 2026-12-22 | 第 41 轮通过 TC-LOG-007，06-B 从 7/11 到 8/11，P0.6 保持 5/7。修复追踪编号读取故障时重复调用的问题，按独立评审建议补验渲染器改写编号。终审 10 核对 184 个后端节点，15 记录开工至单元复验约 4 分钟，未计文档、学习与提交 | backend、API_SPEC、ARCHITECTURE、ADR-004、007、SECURITY、TEST_PLAN、P0_BASELINE、学习目录、开发计划、索引与 CHANGELOG |
| 2026-12-22 | 第 40 轮通过 TC-LOG-005，06-B 从 6/11 到 7/11，P0.6 保持 5/7。独立评审发现最高日志级别下漏记 500，已复现、修复和复验。终审 10 核对 173 个后端节点，15 记录开工至单元复验约 6 分 30 秒，未计文档、学习与提交 | backend、API_SPEC、ARCHITECTURE、ADR-007、SECURITY、TEST_PLAN、P0_BASELINE、学习目录、开发计划、索引与 CHANGELOG |
| 2026-12-22 | 第 39 轮通过 TC-LOG-002，06-B 从 5/11 到 6/11，P0.6 保持 5/7。按独立评审建议检查列表迭代和逐次失败输出。终审 10 核对 159 个后端节点，15 记录开工至单元复验约 2 分 30 秒，未计文档、学习和提交 | 后端日志测试、TEST_PLAN、学习目录、开发计划、索引、根 README、贡献指南、开源基线和 CHANGELOG |
| 2026-12-22 | 第 38 轮通过 TC-LOG-001、TC-SEC-001。独立评审后统一日志级别判断、补强测试全局配置恢复。终审 10 核对 149 个后端节点，15 记录从开工到单元复验约 5 分钟，未计文档、学习与提交。P0.6 保持 5/7 | backend、ARCHITECTURE、ADR-004、007、SECURITY、DEPENDENCIES、TEST_PLAN、P0_BASELINE、学习目录、开发计划、索引和 CHANGELOG |
| 2026-12-22 | 第 37 轮通过 TC-LOG-004。独立只读评审无阻塞项，已补验后台任务退出后恢复原值。终审 10 核对 139 个后端测试节点，15 记录从开工到首轮单元复验约 5 分钟，未计后续复核、文档、学习与提交。P0.6 保持 5/7 | backend、API_SPEC、ARCHITECTURE、ADR-007、TEST_PLAN、P0_BASELINE、学习目录、开发计划、索引和 CHANGELOG |
| 2026-12-20 | 第 36 轮通过 TC-LOG-003，补验重复头、跨域预检和请求头缓存。终审 15 记录开工至单元复验约 4 分钟，未计文档、学习和提交。P0.6 保持 5/7 | backend、API_SPEC、ARCHITECTURE、ADR-007、SECURITY、TEST_PLAN、P0_BASELINE、学习目录、开发计划、索引和 CHANGELOG |
| 2026-12-20 | 第 35 轮通过 TC-LOG-006。终审 15 记录开工至单元复验约 3 分钟，未计学习、文档与提交。P0-09、06 仍未完成，P0.6 保持 5/7 | backend、API_SPEC、ARCHITECTURE、ADR-004、007、SECURITY、TEST_PLAN、P0_BASELINE、学习目录、开发计划、索引和 CHANGELOG |
| 2026-12-20 | 第 34 轮完成 P0-05 / 06-A，P0.6 保持 5/7。终审 10 核对 91 个测试节点均在 backend，15 记录从开工到两层报告核对约 3 分钟，含集成运行约 44 秒，未计文档收尾、学习和提交 | pyproject.toml、TEST_PLAN、DEPENDENCIES、P0_BASELINE、OPEN_SOURCE_BASELINE、后端 README、学习目录、开发计划、索引和 CHANGELOG |
| 2026-12-20 | 第 33 轮 TC-DB-010 九例通过。独立只读评审发现测试抛错时目录残留和子进程超时未收尾，均已修复并复验。终审 10 核对 91 个节点，15 记录 12 月 19 日首段约 4 分钟、20 日恢复至最终联合复验约 12 分钟，跨日审批中断另计，不含学习及提交。P0.6 保持 5/7 | backend/tests、后端 README、ADR-006、TEST_PLAN、DEPENDENCIES、P0_BASELINE、学习目录、开发计划、索引与 CHANGELOG |
| 2026-12-19 | 第 32 轮 TC-DB-009 两种顺序通过。终审 10 核对 82 个节点，15 记录从环境核对到联合复验约 3 分 39 秒，不含学习及提交。P0.6 保持 5/7 | backend/tests、后端 README、ADR-006、TEST_PLAN、DEPENDENCIES、P0_BASELINE、学习目录、开发计划、索引与 CHANGELOG |
| 2026-12-19 | 第 31 轮 TC-DB-008 两个分支通过。终审 10 核对 80 个节点，15 记录从环境核对到联合复验约 2 分 9 秒，不含学习及提交。P0.6 保持 5/7 | backend/tests、后端 README、ADR-006、TEST_PLAN、DEPENDENCIES、P0_BASELINE、学习目录、开发计划、索引与 CHANGELOG |
| 2026-12-19 | 第 30 轮 TC-DB-007 两种执行顺序通过。终审 10 核对 78 个节点，15 记录从环境核对到联合复验约 2 分 10 秒，不含学习及提交。P0.6 保持 5/7 | backend/tests、后端 README、ADR-006、TEST_PLAN、DEPENDENCIES、P0_BASELINE、学习目录、开发计划、索引、根 README、贡献指南、开源基线与 CHANGELOG |
| 2026-12-19 | 第 29 轮 TC-DB-006 四项通过。终审 10 核对 76 个节点，15 记录从环境核对到联合复验约 3 分 46 秒，不含学习及提交。P0.6 保持 5/7 | backend/tests、后端 README、ADR-006、TEST_PLAN、DEPENDENCIES、P0_BASELINE、学习目录、开发计划、索引与 CHANGELOG |
| 2026-12-19 | 第 28 轮 TC-DB-005 通过。终审 10 核对 72 个节点，15 记录从环境核对到联合复验约 2 分 18 秒，不含学习及提交。P0.6 保持 5/7 | backend/tests、后端 README、ADR-006、TEST_PLAN、DEPENDENCIES、P0_BASELINE、学习目录、开发计划、索引与 CHANGELOG |
| 2026-12-18 | 第 27 轮 TC-DB-004 通过。终审 10 核对 71 个节点，15 记录从环境核对到联合复验约 2 分钟，不含学习及提交。P0.6 保持 5/7 | backend/tests、后端 README、ADR-006、TEST_PLAN、DEPENDENCIES、P0_BASELINE、学习目录、开发计划、索引与 CHANGELOG |
| 2026-12-18 | 第 26 轮 TC-DB-003 正常与异常退出通过。终审 10 核对 70 个节点，15 记录从环境核对到联合复验约 4 分钟，不含学习及提交。P0.6 保持 5/7 | backend/tests、后端 README、ADR-006、TEST_PLAN、DEPENDENCIES、P0_BASELINE、学习目录、开发计划、索引与 CHANGELOG |
| 2026-12-18 | 第 25 轮验证 TC-DB-002。终审 10 核对 68 个节点，15 记录约 19 分钟至命令复跑，完整工时待统计。P0.6 保持 5/7 | backend/tests、后端 README、ADR-006、TEST_PLAN、DEPENDENCIES、P0_BASELINE、学习目录、开发计划、索引与 CHANGELOG |
| 2026-12-18 | 第 24 轮实现 TC-DB-001 探活入口，新增 30 条单测。未验真实身份，P0.6 保持 5/7 | backend/tests、TEST_PLAN、ADR-006、DEPENDENCIES、P0_BASELINE、开发计划与索引、学习目录、README 与贡献说明 |
| 2026-12-16 | 补充终审事项 01–17 的任务入口和跨阶段复验提示，原清单保留进度，下一项仍为 P0-05 | DEVELOPMENT_PLAN、INDEX |
| 2026-12-16 | 第二十三轮补齐终审 01 测试库分权设计及 17 中的占位值说明。P0.6 保持 5/7，下一项 P0-05 实施 | DEVELOPMENT_PLAN、INDEX、ADR-006、ARCHITECTURE、DEPENDENCIES、TEST_PLAN、P0_BASELINE、根目录及 backend、deploy、scripts README |
| 2026-12-16 | 第二十二轮跨模块联合终审，记录 17 项整改建议和验收依据。仅审计，P0.6 仍为 5/7 | DEVELOPMENT_PLAN、INDEX |
| 2026-12-16 | 第二十一轮定稿 DEC-029，关闭 OPEN-008。11 项已登记决定全部定稿，新增 10 条待验用例。P0.6 仍为 5/7 | DEVELOPMENT_PLAN、INDEX、PRODUCT_PLAN、ARCHITECTURE、DATA_MODEL、API_SPEC、TEST_PLAN、DEPENDENCIES、PROJECT_CHARTER、ADR-010、ADR-012、AGENTS、根目录及 backend、frontend、processor、dispatcher、scripts README、学习笔记 002、003 |
| 2026-12-16 | 第二十轮确认 DEC-028，关闭 OPEN-007。新增 12 条待验用例，P4 设计待决项清空，余 OPEN-008。P0.6 仍为 5/7 | DEVELOPMENT_PLAN、INDEX、PRODUCT_PLAN、ARCHITECTURE、DATA_MODEL、API_SPEC、TEST_PLAN、DEPENDENCIES、PROJECT_CHARTER、ADR-010、ADR-011、AGENTS、根目录及前后端和 Processor README、学习笔记 003 |
| 2026-12-16 | 第十九轮确认 AGENTS V2.0，用同一任务的分工兼顾交付与学习，明确逐轮备份。仅更新协作规则，P0.6 保持 5/7，仍待 OPEN-007、008 | AGENTS、INDEX、DEVELOPMENT_PLAN、CONVENTIONS、OPEN_SOURCE_BASELINE、CONTRIBUTING、CHANGELOG、学习笔记索引、TEST_PLAN |
| 2026-12-16 | 第十八轮定稿 DEC-027，关闭 OPEN-006。P4、P5 增加绑定和恢复验收，余 2 项待决。P0.6 仍为 5/7 | DEVELOPMENT_PLAN、INDEX、PRODUCT_PLAN、ARCHITECTURE、DATA_MODEL、API_SPEC、TEST_PLAN、DEPENDENCIES、PROJECT_CHARTER、ADR-003、ADR-010、AGENTS、根及前后端和 Processor README、学习笔记索引与 002、003 |
| 2026-12-15 | 第十七轮定稿 DEC-026，关闭 OPEN-010。新增 P4-11、P5-11 与 12 条待验用例，余 3 项待决，P0.6 仍为 5/7 | DEVELOPMENT_PLAN、INDEX、PRODUCT_PLAN、ARCHITECTURE、DATA_MODEL、API_SPEC、TEST_PLAN、DEPENDENCIES、ADR-003/004/009、AGENTS、PROJECT_CHARTER、根目录及前后端 README、学习笔记索引与 009 |
| 2026-12-15 | 第十六轮定稿 DEC-025，关闭 OPEN-002，补充写入、容量、故障和停机条件。新增 12 条待验用例，剩余 4 项待决，P0.6 仍为 5/7 | DEVELOPMENT_PLAN、INDEX、PRODUCT_PLAN、ARCHITECTURE、DATA_MODEL、API_SPEC、TEST_PLAN、DEPENDENCIES、collector / backend / frontend README、学习笔记 001/002 |
| 2026-12-14 | 第十五轮定稿 DEC-024，关闭 OPEN-001。明确入站设备归属、写入前复核与拒收边界，新增 10 条待验用例。余 5 项，P0.6 仍为 5/7 | DEVELOPMENT_PLAN、INDEX、PRODUCT_PLAN、ARCHITECTURE、DATA_MODEL、API_SPEC、TEST_PLAN、ADR-003/004、SECURITY、根目录及 backend / frontend / collector / deploy README、学习笔记 001 |
| 2026-12-14 | 第十四轮定稿 DEC-023，关闭 OPEN-005，补充 Syslog 字段、长度、清理与重试规则及 10 条待验用例。剩 6 项待决，P0.6 仍为 5/7 | DEVELOPMENT_PLAN、INDEX、PRODUCT_PLAN、ARCHITECTURE、DATA_MODEL、API_SPEC、TEST_PLAN、SECURITY、ADR-004、backend / frontend / dispatcher / sample-data README、学习笔记 001/002 |
| 2026-12-14 | 第十三轮定稿 DEC-022，明确多目标路由、并发重试、尝试明细与汇总。增加 14 条待验用例，修正 DR-04/05 和演示顺序。P0.6 仍为 5/7，OPEN-005 未决 | DEVELOPMENT_PLAN、INDEX、PRODUCT_PLAN、ARCHITECTURE、DATA_MODEL、API_SPEC、TEST_PLAN、backend / frontend / dispatcher / sample-data README、学习笔记 002 |
| 2026-12-14 | 第十二轮定稿 DEC-021，新增 P1-22、P6-10，细化正文到期、结果追溯、投递与刷新链清理，新增 15 条待验用例。清理 P2 标题原有行尾空格。仅设计，P0.6 仍为 5/7 | DEVELOPMENT_PLAN、INDEX、PRODUCT_PLAN、ARCHITECTURE、DATA_MODEL、API_SPEC、TEST_PLAN、SECURITY、ADR-001/004/005、backend / frontend / collector / processor / dispatcher / scripts README、学习笔记 002/004 |
| 2026-12-14 | 第十一轮定稿 DEC-020，关闭 OPEN-004 设计项，补充 T1–T3、租约、处理死信和 20 个故障场景。未改实现，P0.6 仍为 5/7 | DEVELOPMENT_PLAN、ARCHITECTURE、DATA_MODEL、PRODUCT_PLAN、API_SPEC、TEST_PLAN、DEPENDENCIES、PROJECT_CHARTER、INDEX、collector / processor README、学习笔记 002 |
| 2026-12-14 | P0.6-07 定稿真实环境验收设计，补充六条环境用例、隔离与回收条件、证据模板及 P1 基线衔接。未运行真实验收，进度仍为 5/7 | DEVELOPMENT_PLAN、TEST_PLAN、P0_BASELINE、DEPENDENCIES、INDEX、根目录及 backend / frontend / deploy / scripts README |
| 2026-12-14 | P0.6-06-C 登记 DEC-019 与开发环境恢复方案，划分脚本分支和独立环境验收，新增 18 条待验用例。06 与 07 仍未完成 | DEVELOPMENT_PLAN、ADR-008、ARCHITECTURE、TEST_PLAN、P0_BASELINE、DEPENDENCIES、PROJECT_CHARTER、INDEX、根目录及 scripts / deploy README |
| 2026-12-14 | P0.6-06-B 完成 DEC-018 日志与异常安全设计，补充请求追踪、探针和错误契约，登记 16 条待验用例。P0-09 与 06 仍未完成 | DEVELOPMENT_PLAN、INDEX、ARCHITECTURE、ADR-004、ADR-007、API_SPEC、DATA_MODEL、TEST_PLAN、DEPENDENCIES、PROJECT_CHARTER、P0_BASELINE、SECURITY、backend / collector / processor / dispatcher / deploy README |
| 2026-12-13 | P0.6-06-A 仅完成 DEC-017 测试隔离设计，区分常规回滚、真实提交与独立迁移。登记 12 条待验用例，统一覆盖率门槛的决策时点，不勾选实现项 | DEVELOPMENT_PLAN、ADR-006、ARCHITECTURE、TEST_PLAN、DEPENDENCIES、P0_BASELINE、OPEN_SOURCE_BASELINE、PROJECT_CHARTER、INDEX、backend/README |
| 2026-12-13 | P0.6-05 登记 DEC-016，明确审计写入早于登录，补齐账户与成员状态、接口及 20 条待运行用例 | DEVELOPMENT_PLAN、PROJECT_CHARTER、PRODUCT_PLAN、INDEX、ARCHITECTURE、DATA_MODEL、API_SPEC、TEST_PLAN、ADR-001、ADR-003 至 005、AGENTS、SECURITY、根目录及前后端 README、学习笔记 004 |
| 2026-12-13 | P0.6-04 解除 P1-18 对后续资源的提前依赖，登记 P1 至 P7 的新增分支、持续回归及 P8 全量复验。区分审计写入和查询，补齐事件与投递查询的任务归属 | DEVELOPMENT_PLAN、TEST_PLAN、DEPENDENCIES、API_SPEC、PRODUCT_PLAN、PROJECT_CHARTER、INDEX |
| 2026-12-13 | P0.6-03 确认 DEC-015，统一密码、令牌、Webhook 摘要、脱敏与证据保护。新增 16 条计划用例，未改代码与迁移 | ADR-004、ADR-001、learning-notes/003、AGENTS、SECURITY、根及 backend / frontend / collector / dispatcher / deploy README、INDEX、PROJECT_CHARTER、PRODUCT_PLAN、ARCHITECTURE、DATA_MODEL、API_SPEC、TEST_PLAN、DEVELOPMENT_PLAN |
| 2026-12-13 | P0.6-02 确认 DEC-014，统一请求级租户授权、五角色矩阵、端点范围与审计，新增 14 条计划用例。无代码或迁移变更 | ADR-003、AGENTS、根及前后端 README、INDEX、PROJECT_CHARTER、PRODUCT_PLAN、ARCHITECTURE、DATA_MODEL、API_SPEC、TEST_PLAN、DEVELOPMENT_PLAN |
| 2026-12-13 | P0.6-01 校正 P0 未结项，补记 P0.5 基础 CI 结果，列出 P1 前待确认事项。历史运行记录保留。 | DEVELOPMENT_PLAN、INDEX、P0_BASELINE、OPEN_SOURCE_BASELINE、TEST_PLAN、ARCHITECTURE、DEPENDENCIES、根及模块 README、CONTRIBUTING、CHANGELOG |
| 2026-12-10 | **P0.5 开源门面落地**：MIT 许可证与元数据、CONTRIBUTING/SECURITY/CODE_OF_CONDUCT/CHANGELOG、CI（后端矩阵 + 前端三检查）、Issue/PR 模板、CONVENTIONS、check.sh 门禁、脚本执行位、compose 口令必填、空目录占位、分支改 main、版本 0.2.0。本地门禁实测全绿（14 passed / 3 deselected）。未验证：CI 实跑、compose 变量报错 | OPEN_SOURCE_BASELINE（新建）、CONVENTIONS（新建）、README、INDEX、CHANGELOG、AGENTS §5 |
| 2026-12-10 | **定位调整（`DEC-013`）**：项目改为求职作品集，不再追求商业价值；`PRODUCT_PLAN` §15 停用；新增 `docs/PROJECT_CHARTER.md`（定位、能力矩阵、阶段优先级、简历素材规则）。**精力分配**：P3/P5/P1 做透，P2/P7 压缩，P8 演练与压测不可省；阶段执行顺序不变（有依赖） | PROJECT_CHARTER（新建）、PRODUCT_PLAN V1.4（§15 停用）、README（定位与许可）、INDEX、AGENTS §1 §2.0 |
| 2026-12-08 | **P0 落地完成**：Python 单分发包（四进程）+ FastAPI 骨架 + 探针 + 异步 DB/Redis 基础设施 + Alembic 空基线 + Pytest（14 passed / 3 skipped）+ Vite/Vue3 前端骨架 + compose/Dockerfile + 三个数据面入口 + dev/migrate/seed 脚本。新增 `DEC-012`；新增 `docs/P0_BASELINE.md` 作为阶段交付说明。未验证：compose 起栈、真实 PG 迁移、3 条集成测试 | P0_BASELINE（新建）、ARCHITECTURE §2.1 + DEC-012、DEPENDENCIES（状态改为已引入）、README（快速开始）、INDEX、TEST_PLAN §8 |
| 2026-12-08 | 确认 Playwright 为正式依赖（`DEC-011` / `ADR-002`）：V1 只要求 Chromium，Pytest 继续负责后端、Playwright 只做前端 E2E，Mock 不得替代 A5/A6 验收。P1-21 扩为"Playwright 落地"；**P0 范围不变**（浏览器与 E2E 不进 P0） | ADR-002（新建）、DEPENDENCIES.md（新建）、PRODUCT_PLAN §6、README 技术栈、TEST_PLAN §1 §2 §7.1 §8、AGENTS §1 §2.1 §5 §6、ARCHITECTURE DEC-011、frontend/README |
| 2026-12-08 | 确认方案 A（`DEC-010` / `ADR-001`）：服务端严格轮转**不设宽限窗口**，前端四层协调（同标签单飞 / Web Locks 跨标签互斥 / BroadcastChannel 广播 / 软锁降级）。P1 新增 19–21 三项任务（认证请求层、跨标签协调、前端认证测试）；测试新增 10 条用例与 §7.1 专项验收 A1–A9；确认生产必须 HTTPS（Web Locks 需 secure context） | ADR-001（新建）、ARCHITECTURE §9.5 + DEC-010、API_SPEC §2.3、README（前端认证契约 + HTTPS 前提）、frontend/README、TEST_PLAN、learning-notes/004、INDEX |
| 2026-12-08 | 评审定稿认证与 IAM 三项决策：`OPEN-003`→`DEC-006`（15min access + 7d refresh 轮转，撤销状态存 PG，不用 Redis 黑名单）、`OPEN-009`→`DEC-007`（refresh 走 HttpOnly Cookie + Origin 校验 + 双提交 CSRF）、`OPEN-011`→`DEC-008` `DEC-009`（V1 做基础 IAM，5 个预置角色）。P1 拆解从 11 项扩为 18 项；阻塞项从 11 项降为 8 项 | ARCHITECTURE（§9 重写、DEC-006~009）、DATA_MODEL（新增 `refresh_tokens`、`roles.scope`、§3.6 角色矩阵）、API_SPEC（§1.7 新章、§2 重写、错误码 +6）、TEST_PLAN（认证用例 10→22 条，总数 78→90）、learning-notes/004 |
| 2026-12-08 | 建立文档体系：README / AGENTS / INDEX / ARCHITECTURE / DATA_MODEL / API_SPEC / DEVELOPMENT_PLAN / TEST_PLAN / learning-notes；代码目录骨架落地；计划书迁移为 `PRODUCT_PLAN.md`；识别 11 项设计空白（`OPEN-001`~`011`） | 全部 |
| 2026-12-08 | 通读产品计划书全文，建立项目基线认知 | — |
