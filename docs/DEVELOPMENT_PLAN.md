# SecData Hub 开发计划与进度

> 文档版本：V1.6
> 文档状态：**执行中（P0 与 P0.5 完成，P1 未开始）**
> 最后更新：2026-12-10
> 上级索引：[INDEX.md](INDEX.md)　｜　路线图来源：[PRODUCT_PLAN.md](PRODUCT_PLAN.md) 第 16 章

**这份文件是「现在到哪了」的唯一准据。** 每次任务开始前先看 §1 进度表；任务结束必须更新勾选、进度表、变更日志。文档与代码不一致时，以本文件的勾选状态 + 代码实际存在为准。

---

## 1. 进度看板

| 阶段 | 名称 | 状态 | 开始 | 完成 | 备注 |
|---|---|---|---|---|---|
| P0 | 工程初始化 | 🟩 已完成（P0-12 除外） | 2026-12-08 | 2026-12-08 | 见 [P0_BASELINE.md](P0_BASELINE.md)；compose 与真实 PG 未验证 |
| P0.5 | 开源门面与规范化 | 🟩 已完成（CI 未实跑） | 2026-12-10 | 2026-12-10 | 见 [OPEN_SOURCE_BASELINE.md](OPEN_SOURCE_BASELINE.md) |
| P1 | 认证 / 租户 / 权限 | ⬜ 未开始 | — | — | 决策已定稿（`DEC-006`~009），可开工 |
| P2 | 设备与接入配置 | ⬜ 未开始 | — | — | 依赖 `OPEN-001` 部分结论 |
| P3 | Collector 与原始日志 | ⬜ 未开始 | — | — | 依赖 `OPEN-001` `OPEN-002` |
| P4 | 解析引擎与模板 | ⬜ 未开始 | — | — | 依赖 `OPEN-006` `OPEN-007` |
| P5 | 消息处理可靠性 | ⬜ 未开始 | — | — | 依赖 `OPEN-004`，本项目技术核心 |
| P6 | 下游转发 | ⬜ 未开始 | — | — | 依赖 `OPEN-005` |
| P7 | 质量看板与报告 | ⬜ 未开始 | — | — | 依赖 P3–P6 数据积累 |
| P8 | 测试 / 部署 / 演示 | ⬜ 未开始 | — | — | 需要前序全部完成 |

状态图例：⬜ 未开始　🟨 进行中　🟩 已完成　🔴 阻塞

**当前一句话状态**：P0 工程骨架已落地并跑通（14 项单测通过、前后端可构建、四进程可启动）；`docker compose` 与真实 PG 迁移因本机无 Docker 未验证。下一阶段 P1（认证 / 租户 / 权限）已具备开工条件。

---

## 2. 阻塞项（未解决前不得进入对应阶段）

| ID | 问题 | 阻塞 | 决策人 |
|---|---|---|---|
| `OPEN-001` | 日志 → `device_id` 映射方式（端口+IP / 一设备一端口 / 显式端点映射） | P2、P3 | 项目负责人 |
| `OPEN-002` | `raw_events` 写入模式（逐条 / 批量 / 批量+spool） | P3 | 项目负责人 |
| `OPEN-004` | 补偿扫描并发领取实现 | P5 | 项目负责人 |
| `OPEN-005` | Syslog 下游输出格式（raw / json / cef） | P6 | 项目负责人 |
| `OPEN-006` | 模板绑定存 `devices` 两列还是独立表 | P4 | 项目负责人 |
| `OPEN-007` | 是否加 trigger 保证模板版本不可变 | P4 | 项目负责人 |
| `OPEN-008` | 隔离区是否支持批量重处理 | P7 | 项目负责人 |
| `OPEN-010` | 事件分页 keyset vs offset | P3 | 项目负责人 |

**已定稿（2026-12-08）**：`OPEN-003` → `DEC-006`（token 轮转，撤销状态存 PG，不用 Redis 黑名单）；`OPEN-009` → `DEC-007`（refresh 走 HttpOnly Cookie + CSRF）；`OPEN-011` → `DEC-008` `DEC-009`（V1 做基础 IAM + 5 个预置角色）。**P0 因此不需要为认证引入 Redis 依赖**，Redis 只服务数据面消息队列。

> 这是**设计空白清单，不是待办清单**。处理方式：选一个备选 → 在 `ARCHITECTURE.md`（或 `DATA_MODEL.md` / `API_SPEC.md`）的决策记录里新增 `DEC-00X` → 从 `OPEN` 表移除 → 同步受影响文档。

---

## 3. 阶段详情

每个任务的完成定义见 `AGENTS.md` §4.4。**一次只做一个任务**，不允许并行铺开。

### P0 工程初始化

**目标**：新机器按 README 能起服务、能跑测试。
**涉及文档**：README（快速开始/端口表）、ARCHITECTURE §10、`.env.example`

- [x] `P0-01` Git 仓库初始化、`.gitignore`（Python / Node / env / 数据卷）、分支约定（main + feature）
- [x] `P0-02` `backend/` FastAPI 骨架：`app/main.py`、`app/core/config.py`（Pydantic Settings）、`/healthz`、`/readyz`
- [x] `P0-03` SQLAlchemy 2 异步引擎 + session 依赖 + 基础模型基类（uuid/timestamptz 约定）
- [x] `P0-04` Alembic 初始化，空库 `upgrade head` / `downgrade base` 跑通
- [x] `P0-05` Pytest 骨架：`pytest.ini`、fixtures（临时库 / 事务回滚）、覆盖率配置
- [x] `P0-06` `deploy/docker-compose.yml`：postgres / redis / backend（含 healthcheck 与 volume）
- [x] `P0-07` `frontend/` Vite + Vue3 + TS + Element Plus + Pinia 骨架，登录页占位与路由守卫空壳
- [x] `P0-08` `.env.example` 全量环境变量 + 注释（密钥类标注"生产必须改"）
- [x] `P0-09` structlog 结构化日志配置（trace_id 注入、敏感字段过滤器）
- [x] `P0-10` collector / processor / dispatcher 三个目录的最小可运行入口（打印配置后退出，不实现业务逻辑）
- [x] `P0-11` `scripts/` 开发脚本（启动、迁移、造种子数据占位）
- [ ] `P0-12` 基础 CI（可选）：lint + type check + unit test

> **P0 不包含 Playwright**（`DEC-011`）。浏览器安装、`playwright.config.ts`、E2E job 全部落在 P1-21，P0 验收仍然只看"能起服务 + `pytest` 通过 + 迁移可用"。不要把 E2E 提前塞进 P0。
>
> **P0 执行记录（2026-12-08，详见 [P0_BASELINE.md](P0_BASELINE.md)）**：P0-01~P0-11 完成。实测：`pytest` 14 passed / 3 skipped（集成用例需真实 PG/Redis）；`ruff check` 与 `ruff format --check` 全通过；`uvicorn` 起服后 `/healthz` 200、`/readyz` 503（无依赖）、`/api/v1/tenants` 404；`python -m collector/processor/dispatcher --once` 均退出码 0；`npm run build` 成功；`alembic upgrade head --sql` 可离线生成 DDL。
> **未验证**：`docker compose up`（本机无 Docker）、对真实 PG 的 `upgrade`/`downgrade`、3 条集成测试。
> **P0-12 未做**：属可选任务，是否启用见 `P0_BASELINE.md` §5.2 Q1。因此 P0 整体标为「完成（P0-12 除外）」。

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
- [x] `P0.5-09` `scripts/check.sh`（本地门禁，与 CI 同套检查）
- [x] `P0.5-10` 脚本执行位 `100755`、`.gitignore` 补密钥模式、空目录补 `.gitkeep`
- [x] `P0.5-11` compose `POSTGRES_PASSWORD` 改为必填，`.env.example` 去掉弱默认值
- [x] `P0.5-12` 分支 `master` → `main`（与 CI 触发分支一致）
- [x] `P0.5-13` 版本号 0.1.0 → 0.2.0（`pyproject` / `package.json` / `CHANGELOG`）

**推迟（不阻塞）**：覆盖率阈值（P5 后）、CODEOWNERS（有第二贡献者）、Dependabot（推送到 GitHub 后）、Release 流程（P5 后）、README 截图/GIF（P3/P5 有可演示链路后）。

**验收（已执行）**

```text
$ ./scripts/check.sh
[ OK ] ruff check / ruff format --check
[ OK ] pytest -m unit   → 14 passed, 3 deselected
[ OK ] vue-tsc --noEmit
[ OK ] prettier --check
门禁全部通过。
```

**未验证**：CI 未在 GitHub 上实际运行（无 remote）；`docker compose config` 对必填变量的报错行为未验证（本机无 Docker）。

---

### P1 认证、租户与权限

**目标**：不同租户用户无法越权读写资源；认证/授权机制按 `DEC-006`~`DEC-009` 落地。
**涉及文档**：API_SPEC §1.7 §2 §3、DATA_MODEL §3、ARCHITECTURE §3 §9、TEST_PLAN `TC-AUTH` `TC-TEN` §7.1、[ADR-001](../docs/adr/ADR-001-refresh-single-flight.md)、`learning-notes/004`

- [ ] `P1-01` 迁移：`users` `roles` `permissions` `user_roles` `role_permissions` `tenants` `tenant_members` `refresh_tokens`
- [ ] `P1-02` 种子数据：5 个预置角色（`DEC-009`）+ 权限字典 + 角色权限映射（DATA_MODEL §3.6）；首个平台管理员由部署脚本创建
- [ ] `P1-03` 密码哈希（argon2id）、登录、失败计数与锁定、`auth.login` 审计
- [ ] `P1-04` Access Token 签发/校验（15 分钟，不放 Cookie）
- [ ] `P1-05` Refresh Token 全链路：随机串生成 → 存 SHA-256 → Cookie 下发（HttpOnly/SameSite=Lax/Path/配置化 Secure）→ 轮转（旧 token 置 `rotated`）→ 登出撤销
- [ ] `P1-06` 重放检测：命中已 `rotated` 的 token → 吊销整个 `family_id` + `REFRESH_TOKEN_REUSED` + 审计 `auth.refresh_replay`
- [ ] `P1-07` 全量撤销：改密、管理员重置、禁用用户、锁定 → 该用户所有 refresh 置撤销
- [ ] `P1-08` CSRF 防护：Origin/Referer 校验 + 双提交 `csrf_token`，仅作用于 `/auth/refresh` `/auth/logout`
- [ ] `P1-09` 用户管理：创建/改资料/禁用启用/重置密码/平台角色授予；最后管理员保护（`LAST_ADMIN_PROTECTED`）
- [ ] `P1-10` 租户成员管理：添加/改角色/移除，审计含 from/to 角色
- [ ] `P1-11` 认证依赖 + 租户上下文解析（tenant_ids 来自 `tenant_members`，不接受客户端传入）
- [ ] `P1-12` RBAC 权限依赖 `require_permission(...)` + 按租户重算权限（不能用 `/auth/me` 的并集做判定）
- [ ] `P1-13` 租户 CRUD + 停用（软停用、审计）
- [ ] `P1-14` `/auth/me` 返回权限与可访问租户；`/auth/change-password`、`/auth/logout-all`
- [ ] `P1-15` 审计基础设施：`audit_logs` 写入 service + 查询接口
- [ ] `P1-16` 前端：登录页（access 存内存、401 自动静默刷新、刷新失败跳登录）、租户列表/详情、成员与角色管理页、菜单按权限渲染
- [ ] `P1-17` 前端：Cookie/CSRF 适配（读取 `csrf_token` 注入请求头），区分开发 HTTP 与生产 HTTPS 配置
- [ ] `P1-18` 租户隔离负向测试（`TC-TEN-001~008`）
- [ ] `P1-19` 前端统一认证请求层：`session.ts`（内存态 + `generation`）/ `refresh.ts`（L1 单飞 + 取锁 + 复核 + 重放一次）/ `http.ts`（Bearer 与 CSRF 注入、401 拦截）
- [ ] `P1-20` 跨标签协调层：`coordinator.ts`（Web Locks 互斥 + 世代复核）+ `channel.ts`（BroadcastChannel 广播刷新结果/登出）+ **降级实现**（无 Web Locks 的软锁、无 BC 的仅抖动），运行时输出能力探测结果
- [ ] `P1-21` Playwright 落地（`DEC-011` / [ADR-002](adr/ADR-002-playwright-browser-e2e.md)）：`@playwright/test` + `install chromium`、`playwright.config.ts`（仅 `chromium` project、`webServer` 托管前端、`trace: 'on-first-retry'`）、首批 `TC-AUTH-026~030`（**同一 `browserContext` 多 `page`**）、CI `frontend-e2e` job（浏览器缓存 + 失败上传报告）；Vitest 覆盖世代复核与重试上限

**验收**：同一条业务链路在两种身份下结果不同（A 租户用户访问 B 租户资源 403/404）；refresh 轮转、重放吊销、改密后旧会话失效、CSRF 拦截均有测试实证；**同标签与跨标签并发刷新各只产生一次刷新请求**（`TC-AUTH-023/026`）。

---

### P2 设备与接入配置

- [ ] `P2-01` 迁移：`devices` `device_endpoints` `ingestion_configs`（含复合 FK）
- [ ] `P2-02` 设备 CRUD + 启用/停用 + 来源白名单
- [ ] `P2-03` 接入端点生成规则（端口分配策略按 `OPEN-001`）
- [ ] `P2-04` 接入配置写入（开关、限流、批量参数）
- [ ] `P2-05` 设备健康视图（`/devices/{id}/health`，数据来自 raw_events 聚合；P3 前可返回空结构并标注）
- [ ] `P2-06` 前端：设备列表/详情、接入配置表单（含端口冲突校验提示）

**验收**：能在租户下登记设备并配置 Syslog TCP/UDP 端点，端口冲突被拦截。

---

### P3 Collector 与原始日志

**目标**：发一条日志，库里能查到原始记录。
**涉及文档**：ARCHITECTURE §4.1、API_SPEC §6 与 §9.1

- [ ] `P3-01` UDP listener（长度上限、丢弃计数、来源地址采集）
- [ ] `P3-02` TCP listener + framing（newline / octet-counting、残留缓冲、连接上限、空闲超时）
- [ ] `P3-03` HTTP Webhook（path token、体大小上限、限流、202 语义）
- [ ] `P3-04` 来源识别（照 `OPEN-001` 结论）+ 未知来源处理分支
- [ ] `P3-05` 有界内存队列 + 背压策略（队列满的行为必须显式实现）
- [ ] `P3-06` Raw Event Writer（写入模式按 `OPEN-002`）
- [ ] `P3-07` 入队 Streams（失败不阻塞持久化）+ `enqueued_at` 更新
- [ ] `P3-08` Collector 指标（`collector_received_total` 等，见 ARCHITECTURE §8.1）
- [ ] `P3-09` 查询接口：`GET /raw-events`、`GET /raw-events/{id}`
- [ ] `P3-10` 前端：原始日志查询页（列表 + 详情）
- [ ] `P3-11` `sample-data/` 日志生成器（可配置速率、多设备、可注入坏数据）

**验收**：生成器发 N 条日志，DB 中 `raw_events` 计数一致（UDP 允许有明确记录的丢弃）；超长/半包/粘包场景行为符合设计。

---

### P4 解析引擎与模板

- [ ] `P4-01` 迁移：`parser_templates` `parser_template_versions`（+ 绑定方案按 `OPEN-006`）
- [ ] `P4-02` Parser 协议与错误模型（`ParseError` 带 stage/code/detail）
- [ ] `P4-03` JSON Parser + KV Parser + 基础 Syslog Parser
- [ ] `P4-04` 字段映射与类型转换（含默认值、`event_data` 保留未映射字段）
- [ ] `P4-05` Schema 校验（必填、类型、枚举）
- [ ] `P4-06` 模板 CRUD + 版本创建（不可变）
- [ ] `P4-07` 模板测试接口（四段输出：原文/解析/映射/错误）
- [ ] `P4-08` 发布 / 绑定 / 回滚 + 审计
- [ ] `P4-09` 前端：模板列表、编辑器、测试器（最重要页面）
- [ ] `P4-10` `normalized_events` 写入（含 `UNIQUE(raw_event_id)` 幂等）

**验收**：同一条原始日志，用指定模板版本能生成可验证标准事件，且事件里记录该版本号。

---

### P5 消息处理可靠性（技术核心）

- [ ] `P5-01` Streams 封装模块（生产/消费/ACK/claim，业务代码不散落 redis 命令）
- [ ] `P5-02` Consumer Group 消费循环（批量读、并发受控、优雅退出）
- [ ] `P5-03` Pending 消息认领（`XAUTOCLAIM`、空闲阈值、认领上限）
- [ ] `P5-04` 补偿扫描任务（按 `OPEN-004`，含并发领取保护与 advisory lock）
- [ ] `P5-05` 幂等：终态直接 ACK、重复处理不产生重复事件
- [ ] `P5-06` 错误分类函数 `classify_error`（唯一判定入口）
- [ ] `P5-07` 有限重试 + 退避 + 超限进隔离/死信
- [ ] `P5-08` `quarantined_events` 写入与查询接口
- [ ] `P5-09` Pending 与积压指标
- [ ] `P5-10` 故障演练：kill -9、Redis 重启、重复投递（`TEST_PLAN.md` 剧本 DR-03/DR-05/DR-06）

**验收**：消费者崩溃后消息被重新认领并处理完成；重复投递不产生第二条标准事件；Redis 短暂不可用后积压自动收敛。

---

### P6 下游转发

- [ ] `P6-01` 迁移：`output_destinations` `delivery_records`（+ `delivery_attempts`）
- [ ] `P6-02` 凭证加解密（密钥来自环境变量，不进日志）
- [ ] `P6-03` HTTP 输出（超时、状态码分类、响应摘要脱敏截断）
- [ ] `P6-04` Syslog 输出（格式按 `OPEN-005`）
- [ ] `P6-05` 投递调度（扫描 `pending/retrying`、按目标限速、并行隔离）
- [ ] `P6-06` 重试退避 + 死信 + 手动重试（含审计与状态校验）
- [ ] `P6-07` 连通性测试接口（区分于真实投递）
- [ ] `P6-08` 前端：目标管理、投递记录、失败重试（危险操作二次确认）
- [ ] `P6-09` 模拟下游服务（`sample-data/` 或 `scripts/`，可开关故障）

**验收**：停掉下游 → 产生失败记录并按退避重试 → 恢复后自动续投；超过上限进死信可手动重试。

---

### P7 质量看板与报告

- [ ] `P7-01` 指标聚合查询（口径必须与 ARCHITECTURE §8.3 一致）
- [ ] `P7-02` `/metrics/*` 四组接口
- [ ] `P7-03` 前端数据质量看板（设备状态 / 接收量 / 解析成功率 / 隔离量 / 投递成功率）
- [ ] `P7-04` 接入验收报告（异步生成 + 导出）
- [ ] `P7-05` Prometheus 抓取配置 + Grafana 仪表盘 JSON（进 `deploy/`）
- [ ] `P7-06` 报告口径说明文案（分母、窗口、样本量）

**验收**：看板每个数字都能在数据库里用 SQL 复现；口径在页面上可见。

---

### P8 测试、部署与演示

- [ ] `P8-01` 单元 + 集成测试补齐（覆盖率报告）
- [ ] `P8-02` 端到端测试脚本（TEST_PLAN §4 场景）
- [ ] `P8-03` 故障演练执行与报告（10 个剧本）
- [ ] `P8-04` 压测脚本 + 真实结果（含 P50/P95/P99、积压峰值与恢复时间）
- [ ] `P8-05` 部署文档（端口、账号、备份、恢复、升级）
- [ ] `P8-06` 备份恢复实操验证（实际跑一次 restore）
- [ ] `P8-07` 演示数据 + 演示脚本（PRODUCT_PLAN §17 的 16 步）
- [ ] `P8-08` 架构图与"面试说明"（能用非 AI 语言讲清核心设计）
- [ ] `P8-09` V1 验收清单逐条核对（TEST_PLAN §7）

**验收**：干净环境部署成功并完整演示核心闭环。

---

## 4. 全局任务（贯穿各阶段）

- [ ] `G-01` 每个模块完成时写 `docs/learning-notes/` 对应笔记（模板见 `learning-notes/README.md`）
- [ ] `G-02` 每个阶段结束执行 `AGENTS.md` §6 收尾清单
- [ ] `G-03` 每次 Schema 变更同步 `DATA_MODEL.md` + 迁移版本号
- [ ] `G-04` 每次接口行为变更同步 `API_SPEC.md`
- [ ] `G-05` 决策记录（`DEC-00X`）在 `ARCHITECTURE.md` §11.2 持续累积

---

## 5. 变更日志

> 追加式，最新在上。每条含日期、内容、影响文档。

| 日期 | 内容 | 影响文档 |
|---|---|---|
| 2026-12-10 | **P0.5 开源门面落地**：MIT 许可证与元数据、CONTRIBUTING/SECURITY/CODE_OF_CONDUCT/CHANGELOG、CI（后端矩阵 + 前端三检查）、Issue/PR 模板、CONVENTIONS、check.sh 门禁、脚本执行位、compose 口令必填、空目录占位、分支改 main、版本 0.2.0。本地门禁实测全绿（14 passed / 3 deselected）。未验证：CI 实跑、compose 变量报错 | OPEN_SOURCE_BASELINE（新建）、CONVENTIONS（新建）、README、INDEX、CHANGELOG、AGENTS §5 |
| 2026-12-10 | **定位调整（`DEC-013`）**：项目改为求职作品集，不再追求商业价值；`PRODUCT_PLAN` §15 停用；新增 `docs/PROJECT_CHARTER.md`（定位、能力矩阵、阶段优先级、简历素材规则）。**精力分配**：P3/P5/P1 做透，P2/P7 压缩，P8 演练与压测不可省；阶段执行顺序不变（有依赖） | PROJECT_CHARTER（新建）、PRODUCT_PLAN V1.4（§15 停用）、README（定位与许可）、INDEX、AGENTS §1 §2.0 |
| 2026-12-08 | **P0 落地完成**：Python 单分发包（四进程）+ FastAPI 骨架 + 探针 + 异步 DB/Redis 基础设施 + Alembic 空基线 + Pytest（14 passed / 3 skipped）+ Vite/Vue3 前端骨架 + compose/Dockerfile + 三个数据面入口 + dev/migrate/seed 脚本。新增 `DEC-012`；新增 `docs/P0_BASELINE.md` 作为阶段交付说明。未验证：compose 起栈、真实 PG 迁移、3 条集成测试 | P0_BASELINE（新建）、ARCHITECTURE §2.1 + DEC-012、DEPENDENCIES（状态改为已引入）、README（快速开始）、INDEX、TEST_PLAN §8 |
| 2026-12-08 | 确认 Playwright 为正式依赖（`DEC-011` / `ADR-002`）：V1 只要求 Chromium，Pytest 继续负责后端、Playwright 只做前端 E2E，Mock 不得替代 A5/A6 验收。P1-21 扩为"Playwright 落地"；**P0 范围不变**（浏览器与 E2E 不进 P0） | ADR-002（新建）、DEPENDENCIES.md（新建）、PRODUCT_PLAN §6、README 技术栈、TEST_PLAN §1 §2 §7.1 §8、AGENTS §1 §2.1 §5 §6、ARCHITECTURE DEC-011、frontend/README |
| 2026-12-08 | 确认方案 A（`DEC-010` / `ADR-001`）：服务端严格轮转**不设宽限窗口**，前端四层协调（同标签单飞 / Web Locks 跨标签互斥 / BroadcastChannel 广播 / 软锁降级）。P1 新增 19–21 三项任务（认证请求层、跨标签协调、前端认证测试）；测试新增 10 条用例与 §7.1 专项验收 A1–A9；确认生产必须 HTTPS（Web Locks 需 secure context） | ADR-001（新建）、ARCHITECTURE §9.5 + DEC-010、API_SPEC §2.3、README（前端认证契约 + HTTPS 前提）、frontend/README、TEST_PLAN、learning-notes/004、INDEX |
| 2026-12-08 | 评审定稿认证与 IAM 三项决策：`OPEN-003`→`DEC-006`（15min access + 7d refresh 轮转，撤销状态存 PG，不用 Redis 黑名单）、`OPEN-009`→`DEC-007`（refresh 走 HttpOnly Cookie + Origin 校验 + 双提交 CSRF）、`OPEN-011`→`DEC-008` `DEC-009`（V1 做基础 IAM，5 个预置角色）。P1 拆解从 11 项扩为 18 项；阻塞项从 11 项降为 8 项 | ARCHITECTURE（§9 重写、DEC-006~009）、DATA_MODEL（新增 `refresh_tokens`、`roles.scope`、§3.6 角色矩阵）、API_SPEC（§1.7 新章、§2 重写、错误码 +6）、TEST_PLAN（认证用例 10→22 条，总数 78→90）、learning-notes/004 |
| 2026-12-08 | 建立文档体系：README / AGENTS / INDEX / ARCHITECTURE / DATA_MODEL / API_SPEC / DEVELOPMENT_PLAN / TEST_PLAN / learning-notes；代码目录骨架落地；计划书迁移为 `PRODUCT_PLAN.md`；识别 11 项设计空白（`OPEN-001`~`011`） | 全部 |
| 2026-12-08 | 通读产品计划书全文，建立项目基线认知 | — |
