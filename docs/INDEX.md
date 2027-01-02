# 文档地图与索引

> 文档版本：V1.85
> 文档状态：部分实现
> 最后更新：2027-01-02
> 上级索引：[README.md](../README.md)　｜　AI 规则：[AGENTS.md](../AGENTS.md)

**这份文件解决的问题**：仓库里有一堆文档时，人和 AI 都会花大量时间猜"该看哪一份、哪一份才是最新的"。这里定义**每份文档的唯一职责**、阅读顺序、以及"改了什么代码要同步哪份文档"。

---

## 1. 文档职责（一份文档只回答一类问题）

| 文档 | 唯一职责 | 不写什么 |
|---|---|---|
| [README.md](../README.md) | 这是什么产品、怎么跑起来、目录长什么样 | 不写详细设计 |
| [AGENTS.md](../AGENTS.md) | 角色分工、风险与确认、红线、完成定义、同步纪律 | 教学节奏和备份步骤见对应专项文档 |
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
| [ADR-003](adr/ADR-003-tenant-authorization-context.md) | 请求级租户选择、后端授权与客户端职责的取舍 | 逐接口规则见 API_SPEC §1.6 和端点表 |
| [ADR-004](adr/ADR-004-sensitive-data-boundary.md) | 凭证签发、存储及敏感数据展示边界 | 接口字段见 API_SPEC，执行记录见 TEST_PLAN |
| [ADR-005](adr/ADR-005-account-lifecycle-and-audit.md) | 账户生命周期、会话失效、成员历史与审计事务 | 具体约束见 DATA_MODEL，验收见 TEST_PLAN §3.1 |
| [ADR-006](adr/ADR-006-test-database-isolation.md) | PostgreSQL [测试库分权](adr/ADR-006-test-database-isolation.md#测试库分权)、事务边界和资源回收 | 验收用例见 [TEST_PLAN §3.9](TEST_PLAN.md#数据库隔离验收)，执行结果见 §8 |
| [ADR-007](adr/ADR-007-safe-logging-and-errors.md) | 运行日志、追踪 ID、异常与探针输出的安全边界 | 字段见架构 §8.2，响应见 API_SPEC §1、§9，验证见 [日志验收矩阵](TEST_PLAN.md#日志与异常安全验收) |
| [ADR-008](adr/ADR-008-development-startup.md) | 开发启动成功条件、截止时间与失败恢复 | 退出码见 [脚本说明](../scripts/README.md#退出码契约)，验证见 [TC-DEV](TEST_PLAN.md#开发启动验收) |
| [ADR-009](adr/ADR-009-event-pagination.md) | 事件分页选择、代价和一致性边界 | 字段见 [API_SPEC §1.4](API_SPEC.md#事件游标契约) |
| [ADR-010](adr/ADR-010-device-parser-bindings.md) | 设备绑定历史和重试选版 | [绑定与回滚](API_SPEC.md#绑定与回滚契约) |
| [ADR-011](adr/ADR-011-published-template-immutability.md) | 模板发布校验、版本保护与权限边界 | [发布契约](API_SPEC.md#模板发布契约) |
| [ADR-012](adr/ADR-012-quarantine-disposition.md) | 隔离终态、只读范围与授权处置 | [隔离区查询](API_SPEC.md#隔离区查询) |
| [学习地图](learning-notes/README.md) | 项目入门、开发路线图、本轮入口、模块导读与专题索引 | 开发与验收状态以开发计划和测试计划为准 |
| [P0.6 导读](learning-notes/README.md#p06-开发准备) | 按模块解释测试环境、请求、日志与开发启动 | 受控测试不代表实际部署通过 |
| [P1 导读](learning-notes/README.md#p1-认证租户与权限) | 从用户与租户建表开始，按业务模块和任务组织问题 | 预习不能充当实现或验收证据 |
| [P1 角色与权限](learning-notes/p1/002-roles-permissions.md) | 权限字典、角色关联、预置初始化与逐请求授权 | 权限矩阵以 DATA_MODEL §3.6 为准 |
| [P1 登录与刷新记录](learning-notes/p1/003-refresh-tokens.md) | 解释登录记录、并发锁定、受限用途、分族、重放、退出、改密与双提交 | 签发和轮转契约见 API_SPEC §2 |
| [P1 审计日志](learning-notes/p1/004-audit-logs.md) | 清理成功批次和审计写入 | 事务边界见 ARCHITECTURE §9.4 |
| [设计专题](learning-notes/README.md#设计专题) | 技术决策的原因、失败场景、限制与演进 | 不抄通用教程 |
| [学习笔记 009](learning-notes/009-postgresql-indexes-and-partitioning.md) | 从 Vue 列表理解复合索引和分区 | 实际执行计划见 TEST_PLAN §6 的验证要求 |

冲突时的优先级与处理方式见 §4。

---

## 2. 阅读顺序

第一次看项目，先读[从零重新认识 SecData Hub](learning-notes/README.md#从零重新认识-secdata-hub)。想知道进度，查看[开发路线图](learning-notes/README.md#开发路线图)。跟着开发时，只读[学习地图页首的本轮问题](learning-notes/README.md)，下面的全局路线按需查阅。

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
→ PROJECT_CHARTER.md（作品集定位与优先级）
→ DEVELOPMENT_PLAN.md §1 + §2（当前阶段 + 阻塞项）
→ PRODUCT_PLAN.md 相关章节 → DEPENDENCIES.md
→ 专项文档 → 对应目录 README 与代码
```

每个新会话先核对当前阶段、阻塞和已确认范围，按[当前任务查终审事项](DEVELOPMENT_PLAN.md#按任务查终审事项)。专项内容按 §2.3 选读，协作规则见 [AGENTS.md](../AGENTS.md)。

旧会话复工或移交时，按[会话恢复与交接](../AGENTS.md#11-会话恢复与交接)核对实际改动和验证依据。新会话仍按上面的顺序阅读。

**下一项**　[P1-09 创建用户](DEVELOPMENT_PLAN.md#下一轮开发交接)。[用户列表和分页总数](learning-notes/p1/001-users-tenants.md#为什么用户列表的总数也要检查权限)已在进程内与真实库验证，默认应用、部署与浏览器待验。P0.6-07 保留到 P8。

### 2.3 单任务场景

| 任务类型 | 必读 |
|---|---|
| 协作与教学 | [分工](../AGENTS.md#0-分工与职责) → [导读写法](learning-notes/README.md#开发会话交接) → [备份](CONVENTIONS.md#43-每轮备份) → [门禁](OPEN_SOURCE_BASELINE.md#4-门禁说明) |
| 加/改接口 | `API_SPEC.md` → `DATA_MODEL.md`（若有表变动）→ `ARCHITECTURE.md` §3 |
| 改表结构 | `DATA_MODEL.md` → `ARCHITECTURE.md` §5（若涉及状态）→ 迁移规范 §13 |
| 动 Collector | [两台设备的例子](learning-notes/001-asyncio-tcp-framing.md#两台设备共用一个出口) → [DEC-024](ARCHITECTURE.md#414-入站端点归属) → [登记契约](API_SPEC.md#41-接入端点管理) → [端点归属验收](TEST_PLAN.md#端点归属验收)。分帧见 ARCHITECTURE §4.1 和 TC-COL-003~007 |
| 动原始日志写入 | [一条日志要等多久](learning-notes/002-redis-streams-reliability.md#一条日志要等多久) → [DEC-025](ARCHITECTURE.md#原始日志批量写入) → [批量参数](API_SPEC.md#批量参数) → [批量写入验收](TEST_PLAN.md#批量写入验收) |
| 动事件分页 | [两分钟看懂翻页](learning-notes/009-postgresql-indexes-and-partitioning.md#两分钟看懂翻页) → [DEC-026](ARCHITECTURE.md#事件列表分页) → [接口](API_SPEC.md#事件游标契约) → [索引](DATA_MODEL.md#事件查询索引) → [验收](TEST_PLAN.md#事件分页验收) |
| 动设备绑定或处理选版 | [一条日志用哪一版](learning-notes/003-parser-template-versioning.md#一条日志用哪一版) → [DEC-027](ARCHITECTURE.md#设备模板绑定) → [接口](API_SPEC.md#绑定与回滚契约) → [约束](DATA_MODEL.md#设备绑定历史) → [验收](TEST_PLAN.md#设备绑定验收) |
| 动模板发布或不可变规则 | [回滚要重新发布吗](learning-notes/003-parser-template-versioning.md#回滚要重新发布吗) → [DEC-028](ARCHITECTURE.md#模板发布事务) → [约束](DATA_MODEL.md#模板版本保护) → [接口](API_SPEC.md#模板发布契约) → [用例](TEST_PLAN.md#模板发布验收) |
| 动隔离区或处置规则 | [隔离之后还能重试吗](learning-notes/002-redis-streams-reliability.md#隔离之后还能重试吗) → [DEC-029](ARCHITECTURE.md#隔离终态与处置) → [处置约束](DATA_MODEL.md#隔离处置约束) → [查询](API_SPEC.md#隔离区查询) → [验收](TEST_PLAN.md#隔离区验收) |
| 动队列/可靠性 | [三分钟入门](learning-notes/002-redis-streams-reliability.md#三分钟入门) → [DEC-020](ARCHITECTURE.md#调度与业务领取) → [处理状态约束](DATA_MODEL.md#处理状态约束) → [故障矩阵](TEST_PLAN.md#原始日志故障矩阵) |
| 动数据保留 | [第 31 天的例子](learning-notes/002-redis-streams-reliability.md#第-31-天还查得到什么) → [保留期限](DATA_MODEL.md#保留期限) → [安全条件](ARCHITECTURE.md#数据到期与清理) → [验收矩阵](TEST_PLAN.md#数据保留验收) |
| 动解析 | `ARCHITECTURE.md` §7 → `learning-notes/003` → `DATA_MODEL.md` §6 |
| 动转发 | [三个目标的例子](learning-notes/002-redis-streams-reliability.md#同一条事件发往三个目标) → [投递事务](ARCHITECTURE.md#投递事务) → [约束](DATA_MODEL.md#投递一致性约束) → [重试接口](API_SPEC.md#手动重试契约) → [投递验收](TEST_PLAN.md#多目标投递验收) |
| 动 Syslog 输出 | [中文计长练习](learning-notes/001-asyncio-tcp-framing.md#两分钟读懂报文长度) → [出站契约](ARCHITECTURE.md#syslog-输出契约) → [配置](API_SPEC.md#syslog-目标配置) → [样例](../sample-data/README.md#syslog-报文样例) → [验收](TEST_PLAN.md#syslog-输出验收) |
| 动指标/看板 | `ARCHITECTURE.md` §8 → `API_SPEC.md` §8 → `TEST_PLAN.md` `TC-MET` |
| 动部署 | `ARCHITECTURE.md` §10 → `README.md` 端口表 → `deploy/` |
| 验收 P0 真实环境 | [前置任务](DEVELOPMENT_PLAN.md) → [执行流程与用例](TEST_PLAN.md#真实环境验收流程) → [记录模板与判定](TEST_PLAN.md#真实环境验收记录模板) → [P0 补验清单](P0_BASELINE.md) |

---

## 3. 文档状态总表

| 文档 | 版本 | 状态 | 覆盖阶段 | 最后更新 |
|---|---|---|---|---|
| README.md | V1.46 | 部分实现（P1 开发中） | 全局 | 2027-01-02 |
| AGENTS.md | V2.12 | 部分实现（协作规则生效） | 全局 | 2026-12-31 |
| CONTRIBUTING.md | V1.18 | 部分实现 | 全局 | 2026-12-31 |
| CHANGELOG.md | V1.34 | 部分实现 | 全局 | 2026-12-31 |
| SECURITY.md | V1.25 | 部分实现（报告流程与安全基线） | 全局 | 2027-01-02 |
| docs/INDEX.md | V1.85 | 部分实现 | 全局 | 2027-01-02 |
| PROJECT_CHARTER.md | V1.12 | 部分实现（项目定位生效） | 全局 | 2026-12-16 |
| CONVENTIONS.md | V1.3 | 部分实现（命名唯一来源） | 全局 | 2026-12-30 |
| OPEN_SOURCE_BASELINE.md | V1.21 | 部分实现（基础 CI 已通过，后台仍有余项） | 全局 | 2026-12-31 |
| PRODUCT_PLAN.md | V1.20 | 部分实现（需求基线，§15 已停用） | 全局 | 2026-12-31 |
| ARCHITECTURE.md | V1.48 | 部分实现（P1 用户列表 DEC-040 已登记） | P0–P8 | 2027-01-02 |
| DATA_MODEL.md | V1.34 | 部分实现（0002 用户与租户，0003 角色与权限，0004 角色关联，0005 成员，0006 刷新令牌，0007 审计） | P1–P8 | 2027-01-02 |
| API_SPEC.md | V1.37 | 部分实现（探针、错误处理与用户列表已在进程内验证） | P0–P7 | 2027-01-02 |
| DEVELOPMENT_PLAN.md | V1.82 | 部分实现（用户列表已验，下一项创建用户，P0.6-07 排至 P8） | P0–P8 | 2027-01-02 |
| TEST_PLAN.md | V1.72 | 部分实现（用户列表已验，默认应用与部署待验） | P0–P8 | 2027-01-02 |
| DEPENDENCIES.md | V1.38 | 部分实现（P1 已引入 argon2-cffi 与 PyJWT） | P0–P8 | 2026-12-31 |
| P0_BASELINE.md | V1.35 | 部分实现（P0-05、09 已验，P0-04 未结） | P0 | 2026-12-30 |
| adr/ADR-001 | V1.6 | 部分实现（后端轮转已测，浏览器待验） | P1、P8 | 2027-01-01 |
| adr/ADR-002 | V1.1 | 设计草案（未实现）（决策已接受） | P1、P8 | 2026-12-27 |
| adr/ADR-003 | V1.9 | 部分实现（首批请求范围已验） | P1–P7 | 2027-01-02 |
| adr/ADR-004 | V1.24 | 部分实现（已验证探针、启停和 HTTP 日志） | P0.6–P8 | 2027-01-02 |
| adr/ADR-005 | V1.16 | 部分实现（登录锁定与首建已验，接口待验） | P1–P8 | 2027-01-02 |
| adr/ADR-006 | V1.23 | 部分实现（已验证分权、模式 A/B、并行隔离、中断回收及模式 C 的 0002～0007 迁移） | P0.6–P8 | 2027-01-02 |
| adr/ADR-007 | V1.14 | 部分实现（已验进程内日志、独立启停和 HTTP 输出） | P0.6–P8 | 2027-01-02 |
| adr/ADR-008 | V1.5 | 部分实现（受控通过 10/10，实际启动待验） | P0.6、P8 | 2026-12-27 |
| adr/ADR-009 | V1.0 | 设计草案（未实现） | P3–P8 | 2026-12-15 |
| adr/ADR-010 | V1.2 | 设计草案（未实现） | P4、P5 | 2026-12-16 |
| adr/ADR-011 | V1.0 | 设计草案（未实现） | P4、P5 | 2026-12-16 |
| adr/ADR-012 | V1.0 | 设计草案（未实现） | P5–P7 | 2026-12-16 |
| backend/README.md | V1.57 | 部分实现 | P0–P8 | 2027-01-02 |
| frontend/README.md | V1.26 | 部分实现 | P0–P7 | 2027-01-02 |
| collector/README.md | V1.7 | 部分实现 | P0–P8 | 2026-12-24 |
| processor/README.md | V1.7 | 部分实现 | P0–P8 | 2026-12-24 |
| dispatcher/README.md | V1.7 | 部分实现 | P0–P8 | 2026-12-24 |
| deploy/README.md | V1.13 | 部分实现 | P0–P8 | 2027-01-01 |
| scripts/README.md | V1.13 | 部分实现（受控通过 10/10，实际启动待验） | P0–P8 | 2027-01-01 |
| sample-data/README.md | V1.1 | 设计草案（未实现） | P3–P8 | 2026-12-14 |
| learning-notes/README.md | V1.57 | 部分实现（项目入门、路线图、47 节导读与 5 篇设计专题，另 4 篇待写） | 全局 | 2027-01-02 |
| [learning-notes/p0-6/001-test-targets.md](learning-notes/p0-6/001-test-targets.md) | V1.1 | 部分实现（测试环境与数据库连接） | P0.6-06-A | 2026-12-28 |
| [learning-notes/p0-6/002-transaction-rollback.md](learning-notes/p0-6/002-transaction-rollback.md) | V1.1 | 部分实现（请求事务与回滚） | P0.6-06-A | 2026-12-28 |
| [learning-notes/p0-6/003-commit-and-concurrency.md](learning-notes/p0-6/003-commit-and-concurrency.md) | V1.1 | 部分实现（真实提交与并发） | P0.6-06-A | 2026-12-28 |
| [learning-notes/p0-6/004-test-coverage.md](learning-notes/p0-6/004-test-coverage.md) | V1.1 | 部分实现（测试覆盖率） | P0.6-06-A | 2026-12-28 |
| [learning-notes/p0-6/005-request-tracing.md](learning-notes/p0-6/005-request-tracing.md) | V1.1 | 部分实现（API 健康检查与请求追踪） | P0.6-06-B | 2026-12-28 |
| [learning-notes/p0-6/006-safe-logging.md](learning-notes/p0-6/006-safe-logging.md) | V1.1 | 部分实现（运行日志与脱敏） | P0.6-06-B | 2026-12-28 |
| [learning-notes/p0-6/007-api-errors.md](learning-notes/p0-6/007-api-errors.md) | V1.1 | 部分实现（表单校验与错误响应） | P0.6-06-B | 2026-12-28 |
| [learning-notes/p0-6/008-server-lifecycle.md](learning-notes/p0-6/008-server-lifecycle.md) | V1.1 | 部分实现（服务启停与 HTTP 响应） | P0.6-06-B | 2026-12-28 |
| [learning-notes/p0-6/009-dev-startup.md](learning-notes/p0-6/009-dev-startup.md) | V1.2 | 部分实现（配置与开发启动） | P0.6-06-C | 2027-01-01 |
| [learning-notes/p0-6/010-docker-engine.md](learning-notes/p0-6/010-docker-engine.md) | V1.1 | 部分实现（Docker 引擎预检） | P0.6-07 | 2026-12-28 |
| [learning-notes/p1/001-users-tenants.md](learning-notes/p1/001-users-tenants.md) | V1.12 | 部分实现（用户、成员、管理员首建与用户列表） | P1-01、02、09 | 2027-01-02 |
| [learning-notes/p1/002-roles-permissions.md](learning-notes/p1/002-roles-permissions.md) | V1.9 | 部分实现（角色、目标授权与权限依赖验证） | P1-01、02、11、12 | 2027-01-02 |
| [learning-notes/p1/003-refresh-tokens.md](learning-notes/p1/003-refresh-tokens.md) | V1.10 | 部分实现（刷新链约束、锁定、访问令牌、轮转、重放、登出、改密和请求校验已验） | P1-01、03、04、05、06、07、08 | 2027-01-02 |
| [learning-notes/p1/004-audit-logs.md](learning-notes/p1/004-audit-logs.md) | V1.10 | 部分实现（批次、账户与权限审计事务） | P1-01、02、03、12、15 | 2027-01-02 |
| learning-notes/001-asyncio-tcp-framing.md | V1.4 | 设计草案（未实现） | P2、P3、P6 | 2026-12-27 |
| learning-notes/002-redis-streams-reliability.md | V1.9 | 设计草案（未实现） | P3–P8 | 2026-12-27 |
| learning-notes/003-parser-template-versioning.md | V1.6 | 设计草案（未实现） | P4、P5 | 2026-12-27 |
| learning-notes/004-refresh-token-rotation.md | V1.9 | 部分实现（后端轮转已测，浏览器待验） | P1 | 2027-01-01 |
| learning-notes/009-postgresql-indexes-and-partitioning.md | V1.2 | 设计草案（未实现） | P3–P8 | 2026-12-27 |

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

**处理技术冲突**　记录冲突双方的章节与影响。按 [AGENTS.md §0](../AGENTS.md#0-分工与职责) 由至少两名子代理独立只读评审并讨论，主代理依据上述优先级及验证证据裁决，统一修正受影响文档并记录理由。仅遇 [§4.1 授权例外](../AGENTS.md#41-方案与确认) 时请项目负责人决定。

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
| `P<n>-<nn>` | 阶段内任务 | `DEVELOPMENT_PLAN.md` | 含 P0.5、P0.6 等子阶段，完成后打勾并保留 |
| `DEC-00X` | 已定架构决策 | `ARCHITECTURE.md` §11.2（专项论证见 `adr/`，`DEC-013` 原文见项目章程 §8） | 只追加，不修改历史决策 |
| `ADR-00X` | 单决策完整论证 | `docs/adr/` | 状态只允许：提议 / 已接受 / 被取代 |
| `DEC-D<X>` | 已定数据决策 | `DATA_MODEL.md` §14.1 | 同上 |
| `OPEN-0XX` | 待决事项 | 分散在各文档末尾，`DEVELOPMENT_PLAN.md` §2 汇总 | 定稿后 → 转为 `DEC` → 从 `OPEN` 表删除 |
| `TC-<模块>-<nn>` | 测试用例 | `TEST_PLAN.md` | 编号不复用 |
| `DR-<nn>` | 故障演练剧本 | `TEST_PLAN.md` §5 | |
| `NNN-<主题>` | 设计专题 | `learning-notes/` | 按专题编号查找 |
| `<阶段>/NNN-<模块>` | 阶段导读 | [学习地图](learning-notes/README.md) | 按 [CONVENTIONS §2](CONVENTIONS.md#2-文件与目录命名) 在阶段内编号，小节用任务号和问题定位 |

**已登记的 `OPEN` 项剩余 0 条**　原 11 项均已定稿。[跨模块联合终审](DEVELOPMENT_PLAN.md#跨模块联合终审)列出 17 项建议。第 01 项在独立 PostgreSQL 上通过[分权验证](TEST_PLAN.md#81-后端pytest)，Compose 仍待验。TC-DB-003～006 已验证模式 A 的外层回滚、会话提交、保存点恢复与越界保护。TC-DB-007～009 已验证模式 B 提交、回滚、锁竞争、超时与并行隔离。TC-DB-010 已验证清理归属与应用子进程中断后的回收。[后端分层覆盖率](TEST_PLAN.md#后端分层覆盖率)已验，P0-05 完成。06-B 的[就绪探针](TEST_PLAN.md#就绪探针单元验证)、[请求 ID 校验](TEST_PLAN.md#请求编号验证)、[追踪隔离](TEST_PLAN.md#请求追踪隔离验证)、[日志字段过滤](TEST_PLAN.md#日志字段过滤验证)、[输入边界](TEST_PLAN.md#日志输入边界验证)、[管理接口错误](TEST_PLAN.md#管理接口错误验证)、[过滤失败](TEST_PLAN.md#过滤失败验证)和[输出失败与标准日志](TEST_PLAN.md#日志输出验证)已通过进程内测试。[四进程启停与配置故障](TEST_PLAN.md#独立进程启停验证)和 [Uvicorn HTTP 输出](TEST_PLAN.md#http-输出验证)已验。06-B 通过 11/11 项，P0-09 已完成。06-C [凭证配置预检](TEST_PLAN.md#开发凭证验证)、[参数及工具预检](TEST_PLAN.md#启动预检验证)、[容器健康复核](TEST_PLAN.md#容器健康验证)与[分阶段启动和 API 就绪](TEST_PLAN.md#分阶段启动验证)及[资源与中断验证](TEST_PLAN.md#资源与中断验证)受控通过 10/10。P0.6 进度 6/7，07 已[复验候选版本](TEST_PLAN.md#第五十轮环境预检)，首次临时目录待核验。完整部署与平台实测排至 P8，不阻塞 P1-01。实施与验收进度见[开发计划](DEVELOPMENT_PLAN.md)。

**已定稿 11 条**　2026-12-16 确认 `OPEN-008` → [DEC-029](ARCHITECTURE.md#隔离终态与处置)（隔离区只读与授权处置）。2026-12-16 确认 `OPEN-007` → [DEC-028](ARCHITECTURE.md#模板发布事务)（发布校验与不可变保护）。2026-12-16 确认 `OPEN-006` → [DEC-027](ARCHITECTURE.md#设备模板绑定)（设备绑定历史和首次领取选版）。2026-12-15 确认 `OPEN-010` → [DEC-026](ARCHITECTURE.md#事件列表分页)（事件游标分页）。2026-12-15 确认 `OPEN-002` → [DEC-025](ARCHITECTURE.md#原始日志批量写入)（小批量写入与整请求提交）。2026-12-14 确认 `OPEN-001` → [DEC-024](ARCHITECTURE.md#414-入站端点归属)（设备接入端点与来源校验）。2026-12-14 确认 `OPEN-005` → [DEC-023](ARCHITECTURE.md#syslog-输出契约)（Syslog 标准事件 JSON）。2026-12-14 确认 `OPEN-004` → [DEC-020](ARCHITECTURE.md#调度与业务领取)（补偿扫描与处理租约）。2026-12-08 已确认 `OPEN-003` → `DEC-006`（token 轮转 + PG 存撤销状态）、`OPEN-009` → `DEC-007`（HttpOnly Cookie + CSRF）、`OPEN-011` → `DEC-008` `DEC-009`（V1 基础 IAM + 5 个预置角色）。定稿流程已完整走一遍，后续照此办理：选备选 → 记 `DEC` → 从 `OPEN` 表移除 → 同步受影响文档 + 测试用例。

---

## 7. 新增文档的准入规则

不是想到一个主题就新建文件。满足以下任一条件才允许新增：

1. 现有文档里已经放不下（单文件超过约 600 行且内容明显分成两类问题）。
2. 有新的**持续更新**维度（如 `docs/reports/` 存放故障演练与压测报告，`docs/adr/` 若决策记录膨胀）。
3. 是阶段产物（演练报告、性能报告、验收报告）。

新增后必须：在本表 §1、§3 登记 → 在 `AGENTS.md` §5 矩阵补一行 → 在 `README.md` 目录树补一行。**三处都改才算加完。**

预计后续会新增（暂未创建，避免空目录）：`docs/reports/`（阶段 8 建立，存放演练/压测/验收报告）。

**ADR 的使用规则（2026-12-08 起）**：凡是"有多个可行方案、需要权衡、且决定后影响多个模块"的决策，除在 `ARCHITECTURE.md` §11.2 登记一行 `DEC-0XX` 外，另建 `docs/adr/ADR-00X-<主题>.md` 承载完整论证（背景、备选与否决理由、后果、残留风险）。一行 `DEC` 负责"可检索"，ADR 负责"可说服"。现有 [ADR-001 会话协调](adr/ADR-001-refresh-single-flight.md)、[ADR-002 浏览器测试](adr/ADR-002-playwright-browser-e2e.md)、[ADR-003 租户授权](adr/ADR-003-tenant-authorization-context.md)、[ADR-004 凭证与敏感数据](adr/ADR-004-sensitive-data-boundary.md)、[ADR-005 账户与审计](adr/ADR-005-account-lifecycle-and-audit.md)、[ADR-006 测试隔离](adr/ADR-006-test-database-isolation.md)、[ADR-007 日志与异常安全](adr/ADR-007-safe-logging-and-errors.md)、[ADR-008 开发启动](adr/ADR-008-development-startup.md)、[ADR-009 事件分页](adr/ADR-009-event-pagination.md)、[ADR-010 设备模板绑定](adr/ADR-010-device-parser-bindings.md)、[ADR-011 发布版本保护](adr/ADR-011-published-template-immutability.md)、[ADR-012 隔离区处置](adr/ADR-012-quarantine-disposition.md)。

---

## 变更记录

| 日期 | 版本 | 变更 |
|---|---|---|
| 2027-01-02 | V1.85 | 同步 DEC-040、用户列表实测与导读，下一项创建用户。 |
| 2027-01-02 | V1.84 | 同步 DEC-039、权限依赖和操作审计实测，更新导读与下一项。 |
| 2027-01-02 | V1.83 | 同步 DEC-038、首批请求范围及权限导读，转入 P1-12。 |
| 2027-01-01 | V1.82 | 同步 DEC-037、来源与双提交校验、导读及授权前置任务。 |
| 2027-01-01 | V1.81 | 同步 DEC-036、本人改密服务、导读与 P1-08 交接。 |
| 2027-01-01 | V1.80 | 同步 DEC-035、当前登录退出、导读和 P1-07 交接。 |
| 2026-12-31 | V1.79 | 同步 DEC-034、刷新轮转与重放服务、导读和登出交接。 |
| 2026-12-31 | V1.78 | 登记 P1-05 首发服务、DEC-033 和两次登录的分族导读。 |
| 2026-12-31 | V1.77 | 登记 P1-04 服务实测、DEC-032 和受限令牌导读。 |
| 2026-12-31 | V1.76 | 同步协作流程、AI 代码审查与 PR 模板，保留开发阶段和验收范围。 |
| 2026-12-31 | V1.75 | 登记 P1-03 服务验证、并发锁定导读与 P1-04 交接。 |
| 2026-12-30 | V1.74 | 登记管理员初始化、凭证依赖、提交异常复验和 P1-03 交接。 |
| 2026-12-30 | V1.73 | 登记 P1-02 收尾时的开发会话切换提醒。 |
| 2026-12-30 | V1.72 | 增加会话恢复入口，同步协作、交接和复验规则。 |
| 2026-12-30 | V1.71 | 登记预置权限整套核验、DEC-030 和首个管理员交接。 |
| 2026-12-30 | V1.70 | 登记审计服务、模式 B 提交验证与 P1-02 交接。 |
| 2026-12-29 | V1.69 | 登记 0007 审计日志表、P1-01 完成和 P1-15 交接。 |
| 2026-12-29 | V1.68 | 登记 0006 刷新令牌表、数据库验证和登录与刷新记录导读。 |
| 2026-12-29 | V1.67 | 同步开发会话授权范围、技术冲突裁决与交接流程。 |
| 2026-12-29 | V1.66 | 登记 0005 租户成员表、部分唯一索引实测与重新加入导读。 |
| 2026-12-28 | V1.65 | 登记 0004 角色关联、外键验证与联合主键导读。 |
| 2026-12-28 | V1.64 | 登记 0003 角色与权限字典、实测和新模块导读。 |
| 2026-12-28 | V1.63 | 学习地图加入项目入门和开发路线图，补齐 P0.6、P1 已有模块图解。 |
| 2026-12-28 | V1.62 | P1-01 完成首批两表及模式 C 的 0002 验证，登记锁定约束导读。 |
| 2026-12-27 | V1.61 | 登记 P0.6、P1 模块导读与学习交接模板，保留专题编号。 |
| 2026-12-27 | V1.60 | 登记 P1-01 交接、P8 部署补验时点与第二十八课。 |
| 2026-12-27 | V1.59 | 登记 07 前置复验、部署阻塞和第二十七课。 |
| 2026-12-27 | V1.58 | 登记 06 受控验收完成、07 前置工作与第二十六课。 |
| 2026-12-27 | V1.57 | 登记 TC-DEV-004、007、008 受控验证与第二十五课 |
| 2026-12-27 | V1.56 | 登记 TC-DEV-005、006 受控验证与第二十四课 |
| 2026-12-27 | V1.55 | 登记 TC-DEV-001、002 受控验证与第二十三课 |
| 2026-12-26 | V1.54 | 登记 TC-DEV-003 受控验证、凭证分离与第二十二课 |
| 2026-12-26 | V1.53 | 登记 P0-09 完成、TC-LOG-010 实测与第二十一课 |
| 2026-12-24 | V1.52 | 同步 TC-LOG-009、四进程启停边界和第二十课 |
| 2026-12-24 | V1.51 | 同步 AGENTS V2.5、全部 19 课与五篇专题，开发进度保持不变 |
| 2026-12-24 | V1.50 | 登记 TC-LOG-008 和第十九课，下一项为 TC-LOG-009 |
| 2026-12-22 | V1.49 | 登记 TC-LOG-007 和第十八课，下一项为 TC-LOG-008 |
| 2026-12-22 | V1.48 | 登记 TC-LOG-005 和第十七课，下一项为 TC-LOG-007 |
| 2026-12-22 | V1.47 | 登记 TC-LOG-002 和第十六课，下一项为 TC-LOG-005 |
| 2026-12-22 | V1.46 | 登记 TC-LOG-001、TC-SEC-001 和第十五课，下一项为 TC-LOG-002 |
| 2026-12-22 | V1.45 | 同步 AGENTS V2.4 与实施阶段学习指导，保留按风险独立评审 |
| 2026-12-22 | V1.44 | 登记 TC-LOG-004 验证和第十四课，下一项为 TC-LOG-001 |
| 2026-12-20 | V1.43 | 登记 TC-LOG-003 验证与第十三课，下一项为 TC-LOG-004 |
| 2026-12-20 | V1.42 | 登记 TC-LOG-006 的验证范围及第十二课，P0-09 保持未完成 |
| 2026-12-20 | V1.41 | 登记 P0-05 完成、两层报告及第十一课，下一项为 06-B |
| 2026-12-20 | V1.40 | 同步第 33 轮起的风险分工、独立评审及交接规则 |
| 2026-12-20 | V1.39 | 登记 TC-DB-010 回收实测、第十课与分层覆盖率待办 |
| 2026-12-19 | V1.38 | 登记 TC-DB-009 并行隔离、反序重跑与第九课 |
| 2026-12-19 | V1.37 | 登记 TC-DB-008 锁等待实测和第八课，下一项为并行隔离 |
| 2026-12-19 | V1.36 | 登记 TC-DB-007 两种操作顺序、第七课与独立测试运行条件 |
| 2026-12-19 | V1.35 | 登记 TC-DB-006 四项越界实测、第六课和模式 B 下一项 |
| 2026-12-19 | V1.34 | 登记 TC-DB-005 实测、第五课与下一项事务越界验证 |
| 2026-12-18 | V1.33 | 记录 TC-DB-004 实测，更新第 4 课与下一项任务 |
| 2026-12-18 | V1.32 | 登记模式 A 正常及异常退出实测和学习入口 |
| 2026-12-18 | V1.31 | TC-DB-002 通过本机 PostgreSQL 16 实测，更新证据与剩余任务 |
| 2026-12-18 | V1.30 | P0-05 开始实施，登记 TC-DB-001 探活入口和真实验收边界 |
| 2026-12-16 | V1.29 | 在新会话阅读顺序中链接终审事项与任务对照表 |
| 2026-12-16 | V1.28 | 终审 01 分权设计已定，更新验收入口与下一项任务 |
| 2026-12-16 | V1.27 | 增加跨模块联合终审入口，区分原有决策与待确认的整改建议 |
| 2026-12-16 | V1.26 | DEC-029 登记 ADR-012，关闭 OPEN-008，当前无待决项 |
| 2026-12-16 | V1.25 | DEC-028 登记 ADR-011，关闭 OPEN-007，余 1 项 |
| 2026-12-16 | V1.24 | AGENTS V2.0 登记学习指导、协作分工和备份入口，同步贡献指南与变更记录 |
| 2026-12-16 | V1.23 | DEC-027 登记 ADR-010，关闭 OPEN-006，余 2 项 |
| 2026-12-15 | V1.22 | DEC-026 登记 ADR-009 与学习笔记 009，关闭 OPEN-010，余 3 项 |
| 2026-12-15 | V1.21 | 登记 DEC-025 和批量写入验收，OPEN-002 已定，余 4 项 |
| 2026-12-14 | V1.20 | DEC-024 登记入站端点与归属验收，OPEN-001 已定，余 5 项 |
| 2026-12-14 | V1.19 | DEC-023 登记 Syslog 输出与学习笔记 001，OPEN-005 已定，余 6 项 |
| 2026-12-14 | V1.18 | DEC-022 登记逐目标投递、版本复核和验收入口，补充 sample-data 索引 |
| 2026-12-14 | V1.17 | DEC-021 登记正文、投递、审计和刷新链的保留规则，新增阅读入口 |
| 2026-12-14 | V1.16 | 登记 DEC-020、学习笔记 002 和故障矩阵，OPEN-004 已定，余 7 项 |
| 2026-12-14 | V1.15 | P0.6-07 新增真实环境验收与记录入口，同步五份专项及索引文档和五份 README 的状态 |
| 2026-12-14 | V1.14 | P0.6-06-C 登记 DEC-019、ADR-008，补充脚本说明索引及开发启动验收入口 |
| 2026-12-14 | V1.13 | P0.6-06-B 登记 DEC-018 和 ADR-007，同步四进程、代理、API、数据与测试设计 |
| 2026-12-13 | V1.12 | P0.6-06-A 登记 DEC-017 和 ADR-006，同步测试设计、验收安排与覆盖率计划 |
| 2026-12-13 | V1.11 | P0.6-05 登记 DEC-016 与 ADR-005，同步审计、账户与成员规则、测试和学习笔记 004 |
| 2026-12-13 | V1.10 | P0.6-04 同步[分阶段验收矩阵](TEST_PLAN.md#分阶段验收矩阵)、阶段任务、依赖分工及 V1 复验标准 |
| 2026-12-13 | V1.9 | P0.6-03 登记 ADR-004 与 DEC-015，更新安全边界、各模块说明、ADR-001、学习笔记 003 及用例的文档版本 |
| 2026-12-13 | V1.8 | P0.6-02 登记 ADR-003 与 DEC-014，同步角色、端点、测试和前后端说明的版本。 |
| 2026-12-13 | V1.7 | P0.6-01 同步文档版本和阶段状态，校正 OPEN 分布，补充项目章程入口与 DEC-013 来源。 |
| 2026-12-10 | V1.6 | 开源门面落地：登记 `CONVENTIONS.md`（命名唯一来源）与 `OPEN_SOURCE_BASELINE.md`；README/AGENTS/DEVELOPMENT_PLAN 同步；新增 P0.5 阶段 |
| 2026-12-10 | V1.5 | 按 `DEC-013` 调整项目定位为求职作品集：新增 `PROJECT_CHARTER.md` 并注册为定位唯一来源；`PRODUCT_PLAN` §15 标注停用（V1.4）；README 许可章节改写 |
| 2026-12-08 | V1.4 | P0 落地：登记 `P0_BASELINE.md`；文档状态表全面更新（ARCHITECTURE → 部分实现、TEST_PLAN → 部分执行、DEVELOPMENT_PLAN → P0 完成）；新增 `DEC-012` |
| 2026-12-08 | V1.3 | 登记 `DEPENDENCIES.md`（依赖唯一登记处）与 `ADR-002`（Playwright / `DEC-011`）；文档状态表更新 |
| 2026-12-08 | V1.2 | 建立 `docs/adr/` 与 ADR 使用规则；登记 `ADR-001`（`DEC-010`：前端会话协调 + 服务端严格轮转）；状态表升版 |
| 2026-12-08 | V1.1 | 认证与 IAM 三项决策定稿（`DEC-006`~`DEC-009`）：待决项 11 → 8，ARCHITECTURE/DATA_MODEL/API_SPEC/TEST_PLAN/DEVELOPMENT_PLAN 全部升版；新增 `learning-notes/004`；文档状态表同步 |
| 2026-12-08 | V1.0 | 首次建立：9 份文档职责划分、三条阅读路径、状态总表、冲突优先级、编号约定、新增文档准入规则 |
