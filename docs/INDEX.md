# 文档地图与索引

> 文档版本：V1.6
> 文档状态：**生效**
> 最后更新：2026-12-10
> 上级入口：[README.md](../README.md)　｜　AI 规则：[AGENTS.md](../AGENTS.md)

**这份文件解决的问题**：仓库里有一堆文档时，人和 AI 都会花大量时间猜"该看哪一份、哪一份才是最新的"。这里定义**每份文档的唯一职责**、阅读顺序、以及"改了什么代码要同步哪份文档"。

---

## 1. 文档职责（一份文档只回答一类问题）

| 文档 | 唯一职责 | 不写什么 |
|---|---|---|
| [README.md](../README.md) | 这是什么产品、怎么跑起来、目录长什么样 | 不写详细设计 |
| [AGENTS.md](../AGENTS.md) | AI 工作规则、红线、完成定义、文档同步纪律 | 不写产品与技术细节 |
| [PROJECT_CHARTER.md](PROJECT_CHARTER.md) | **项目定位**：是什么/不是什么、目标、工程能力矩阵、阶段优先级、简历素材规则 | 不写功能细节与技术方案 |
| [CONVENTIONS.md](CONVENTIONS.md) | **命名与结构约定**：目录职责、文件/代码/DB/API/环境变量命名、分支与提交 | 不写产品需求 |
| [OPEN_SOURCE_BASELINE.md](OPEN_SOURCE_BASELINE.md) | 开源门面方案与落地状态：优先级分档、门禁、GitHub 手动清单、未验证项 | 不写业务流程 |
| [PRODUCT_PLAN.md](PRODUCT_PLAN.md) | **做什么、为什么做、给谁做、V1 边界、商业假设** | 不写字段类型、不写接口出入参 |
| [ARCHITECTURE.md](ARCHITECTURE.md) | 进程拓扑、链路、状态机、可靠性语义、可观测性、决策记录 | 不写具体表字段、不写 HTTP 参数 |
| [DATA_MODEL.md](DATA_MODEL.md) | 表、字段、类型、约束、索引、枚举、保留策略、迁移规范 | 不写业务动机、不写接口 |
| [API_SPEC.md](API_SPEC.md) | 接口契约：路径、请求、响应、错误码、权限 | 不解释为什么这样设计（放到 ARCHITECTURE） |
| [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md) | **现在到哪一步、下一步做什么、什么在阻塞** | 不重复技术设计 |
| [TEST_PLAN.md](TEST_PLAN.md) | 测试分层、用例矩阵、演练剧本、验收清单、真实执行结果 | 不写实现方案 |
| [DEPENDENCIES.md](DEPENDENCIES.md) | **第三方依赖的唯一登记处**：用途、引入阶段、状态、确认依据、测试运行器分工 | 不写版本号细节（以 lock 文件为准） |
| [P0_BASELINE.md](P0_BASELINE.md) | **阶段交付说明**：P0 写了什么、与计划书的对应、已验证/未验证清单、假设与待确认项 | 不重复 DATA_MODEL 的字段定义 |
| [adr/](adr/) | **单个重要决策的完整论证**：背景 / 决策 / 备选与否决理由 / 影响 / 残留风险 | 不做全景描述（全景在 ARCHITECTURE） |
| [learning-notes/](learning-notes/README.md) | 每个技术决策的"为什么 + 失败场景 + 限制 + 演进" | 不抄通用教程，不写与本项目无关的内容 |

冲突时的优先级与处理方式见 §4。

---

## 2. 阅读顺序

### 2.1 人类新接手（约 40 分钟）

```
README.md（5 min）→ 本文档（5 min）→ PRODUCT_PLAN.md §1–§2（10 min，知道边界）
→ ARCHITECTURE.md §2–§6（15 min，知道链路和难点）
→ DEVELOPMENT_PLAN.md §1（5 min，知道现在在哪）
```

### 2.2 AI 冷启动（每个新会话必做）

```
AGENTS.md（规则）
→ 本文档（地图 + 优先级）
→ DEVELOPMENT_PLAN.md §1 + §2（当前阶段 + 阻塞项）
→ 本次任务涉及的那一份专项文档
```

不允许跳过 `DEVELOPMENT_PLAN.md`。不知道当前阶段就开始写代码，是本项目最高频的失控原因。

### 2.3 单任务场景

| 任务类型 | 必读 |
|---|---|
| 加/改接口 | `API_SPEC.md` → `DATA_MODEL.md`（若有表变动）→ `ARCHITECTURE.md` §3 |
| 改表结构 | `DATA_MODEL.md` → `ARCHITECTURE.md` §5（若涉及状态）→ 迁移规范 §13 |
| 动 Collector | `ARCHITECTURE.md` §4.1 → `learning-notes/001` → `TEST_PLAN.md` `TC-COL` |
| 动队列/可靠性 | `ARCHITECTURE.md` §4.2 §6 → `learning-notes/002` → `TEST_PLAN.md` `TC-MQ` |
| 动解析 | `ARCHITECTURE.md` §7 → `learning-notes/003` → `DATA_MODEL.md` §6 |
| 动转发 | `ARCHITECTURE.md` §4.4 §6.4 → `DATA_MODEL.md` §8 → `TEST_PLAN.md` `TC-DLV` |
| 动指标/看板 | `ARCHITECTURE.md` §8 → `API_SPEC.md` §8 → `TEST_PLAN.md` `TC-MET` |
| 动部署 | `ARCHITECTURE.md` §10 → `README.md` 端口表 → `deploy/` |

---

## 3. 文档状态总表

| 文档 | 版本 | 状态 | 覆盖阶段 | 最后更新 |
|---|---|---|---|---|
| README.md | V1.3 | 生效（含徽章、许可、参与入口） | 全局 | 2026-12-10 |
| AGENTS.md | V1.2 | 生效 | 全局 | 2026-12-10 |
| docs/INDEX.md | V1.6 | 生效 | 全局 | 2026-12-10 |
| PROJECT_CHARTER.md | V1.0 | **生效（当前定位）** | 全局 | 2026-12-10 |
| CONVENTIONS.md | V1.0 | **生效（命名唯一来源）** | 全局 | 2026-12-10 |
| OPEN_SOURCE_BASELINE.md | V1.0 | **已落地**（含推迟项） | 全局 | 2026-12-10 |
| PRODUCT_PLAN.md | V1.4 | 需求基线（§15 已停用） | 全局 | 2026-12-10 |
| ARCHITECTURE.md | V1.4 | **部分实现**（P0 骨架已落地） | P0–P8 | 2026-12-08 |
| DATA_MODEL.md | V1.1 | 设计草案（无业务表，仅空基线迁移） | P1–P6 | 2026-12-08 |
| API_SPEC.md | V1.2 | 设计草案（未实现） | P1–P7 | 2026-12-08 |
| DEVELOPMENT_PLAN.md | V1.4 | 执行中（P0 完成，P1 未开始） | P0–P8 | 2026-12-08 |
| TEST_PLAN.md | V1.4 | 部分执行（P0 单测 14 passed / 3 skipped；业务用例 0 条） | P0–P8 | 2026-12-08 |
| DEPENDENCIES.md | V1.1 | 生效（P0 依赖已引入，P1+ 计划中） | P0–P8 | 2026-12-08 |
| P0_BASELINE.md | V1.0 | **P0 已完成**（含未验证清单） | P0 | 2026-12-08 |
| adr/ADR-001 | V1.0 | **已接受（Accepted）** | P1、P8 | 2026-12-08 |
| adr/ADR-002 | V1.0 | **已接受（Accepted）** | P1、P8 | 2026-12-08 |
| learning-notes/README.md | V1.2 | 生效（9 篇索引，4 篇已成文） | 全局 | 2026-12-08 |

状态只有三种取值：**设计草案（未实现）** / **部分实现** / **已实现（与代码一致）**。状态必须诚实——代码没有的功能不得标"已实现"。

---

## 4. 文档冲突

**优先级**

```
PRODUCT_PLAN.md（产品范围）
  > ARCHITECTURE.md（架构与可靠性语义）
  > DATA_MODEL.md（数据结构）
  > API_SPEC.md（对外契约）
  > README / learning-notes / 代码注释
```

**发现冲突时不要自行选一方继续写**。必须：记录「哪份文档哪一节 vs 哪份文档哪一节」→ 说明对实现的影响 → 给出对齐建议 → 由项目负责人确认 → 一次性修正所有受影响文档，并在各自变更记录里注明。

---

## 5. 文档同步矩阵

**权威表格在 [AGENTS.md §5](../AGENTS.md#5-文档同步矩阵本仓库最重要的纪律)**，那里写明了「改了什么 → 必须更新哪份文档 → 具体动作」。这里只强调三条最容易被漏掉的：

1. **Redis Streams / 可靠性语义变化 → 必须改 `ARCHITECTURE.md` §4.2 §6**，并检查 `learning-notes/002` 是否需要更新。
2. **数据库新增字段 → 必须改 `DATA_MODEL.md` 并标注迁移版本号**（不是只写迁移脚本）。
3. **接口行为变化 → 必须改 `API_SPEC.md`**，包括错误码与状态码语义，哪怕只是"从 200 改成 202"。

---

## 6. 编号约定（跨文档通用）

| 前缀 | 含义 | 定义位置 | 规则 |
|---|---|---|---|
| `P0`–`P8` | 开发阶段 | `DEVELOPMENT_PLAN.md` | 阶段号固定，不重排 |
| `P<n>-<nn>` | 阶段内任务 | `DEVELOPMENT_PLAN.md` | 完成后打勾并保留 |
| `DEC-00X` | 已定架构决策 | `ARCHITECTURE.md` §11.2（完整论证在 `adr/ADR-00X`） | 只追加，不修改历史决策 |
| `ADR-00X` | 单决策完整论证 | `docs/adr/` | 状态只允许：提议 / 已接受 / 被取代 |
| `DEC-D<X>` | 已定数据决策 | `DATA_MODEL.md` §14.1 | 同上 |
| `OPEN-0XX` | 待决事项 | 分散在各文档末尾，`DEVELOPMENT_PLAN.md` §2 汇总 | 定稿后 → 转为 `DEC` → 从 `OPEN` 表删除 |
| `TC-<模块>-<nn>` | 测试用例 | `TEST_PLAN.md` | 编号不复用 |
| `DR-<nn>` | 故障演练剧本 | `TEST_PLAN.md` §5 | |
| `NNN-<主题>` | 学习笔记 | `learning-notes/` | 顺序递增 |

**当前待决项共 8 条**：`OPEN-001` `OPEN-002` `OPEN-004` `OPEN-005` `OPEN-006` `OPEN-007` `OPEN-008` `OPEN-010`，汇总在 `DEVELOPMENT_PLAN.md` §2，分别在 `ARCHITECTURE.md`（3 条）、`DATA_MODEL.md`（3 条）、`API_SPEC.md`（1 条）、以及 Collectors 相关的 `OPEN-001/002` 中给出备选方案。

**已定稿 3 条**（2026-12-08）：`OPEN-003` → `DEC-006`（token 轮转 + PG 存撤销状态）、`OPEN-009` → `DEC-007`（HttpOnly Cookie + CSRF）、`OPEN-011` → `DEC-008` `DEC-009`（V1 基础 IAM + 5 个预置角色）。定稿流程已完整走一遍，后续照此办理：选备选 → 记 `DEC` → 从 `OPEN` 表移除 → 同步受影响文档 + 测试用例。

---

## 7. 新增文档的准入规则

不是想到一个主题就新建文件。满足以下任一条件才允许新增：

1. 现有文档里已经放不下（单文件超过约 600 行且内容明显分成两类问题）。
2. 有新的**持续更新**维度（如 `docs/reports/` 存放故障演练与压测报告，`docs/adr/` 若决策记录膨胀）。
3. 是阶段产物（演练报告、性能报告、验收报告）。

新增后必须：在本表 §1、§3 登记 → 在 `AGENTS.md` §5 矩阵补一行 → 在 `README.md` 目录树补一行。**三处都改才算加完。**

预计后续会新增（暂未创建，避免空目录）：`docs/reports/`（阶段 8 建立，存放演练/压测/验收报告）。

**ADR 的使用规则（2026-12-08 起）**：凡是"有多个可行方案、需要权衡、且决定后影响多个模块"的决策，除在 `ARCHITECTURE.md` §11.2 登记一行 `DEC-0XX` 外，另建 `docs/adr/ADR-00X-<主题>.md` 承载完整论证（背景、备选与否决理由、后果、残留风险）。一行 `DEC` 负责"可检索"，ADR 负责"可说服"。目前只有 [ADR-001](adr/ADR-001-refresh-single-flight.md)。

---

## 变更记录

| 日期 | 版本 | 变更 |
|---|---|---|
| 2026-12-10 | V1.6 | 开源门面落地：登记 `CONVENTIONS.md`（命名唯一来源）与 `OPEN_SOURCE_BASELINE.md`；README/AGENTS/DEVELOPMENT_PLAN 同步；新增 P0.5 阶段 |
| 2026-12-10 | V1.5 | 按 `DEC-013` 调整项目定位为求职作品集：新增 `PROJECT_CHARTER.md` 并注册为定位唯一来源；`PRODUCT_PLAN` §15 标注停用（V1.4）；README 许可章节改写 |
| 2026-12-08 | V1.4 | P0 落地：登记 `P0_BASELINE.md`；文档状态表全面更新（ARCHITECTURE → 部分实现、TEST_PLAN → 部分执行、DEVELOPMENT_PLAN → P0 完成）；新增 `DEC-012` |
| 2026-12-08 | V1.3 | 登记 `DEPENDENCIES.md`（依赖唯一登记处）与 `ADR-002`（Playwright / `DEC-011`）；文档状态表更新 |
| 2026-12-08 | V1.2 | 建立 `docs/adr/` 与 ADR 使用规则；登记 `ADR-001`（`DEC-010`：前端会话协调 + 服务端严格轮转）；状态表升版 |
| 2026-12-08 | V1.1 | 认证与 IAM 三项决策定稿（`DEC-006`~`DEC-009`）：待决项 11 → 8，ARCHITECTURE/DATA_MODEL/API_SPEC/TEST_PLAN/DEVELOPMENT_PLAN 全部升版；新增 `learning-notes/004`；文档状态表同步 |
| 2026-12-08 | V1.0 | 首次建立：9 份文档职责划分、三条阅读路径、状态总表、冲突优先级、编号约定、新增文档准入规则 |
