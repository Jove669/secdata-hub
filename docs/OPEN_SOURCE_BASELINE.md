# 开源门面与初期规范化：实施方案与落地状态

> 文档版本：V1.21
> 文档状态：部分实现
> 最后更新：2026-12-31
> 上级索引：[INDEX.md](INDEX.md)　｜　定位：[PROJECT_CHARTER.md](PROJECT_CHARTER.md)　｜　版本记录：[CHANGELOG.md](../CHANGELOG.md) 0.2.0

本文解决一个问题：**项目要在明年 3 月收工时能直接作为公开仓库展示，现在缺哪些"门面"和"规矩"，哪些必须现在补、哪些可以等模块开发时再补。**

原则：**门面不是装饰。** 每一份门面文件都必须对应一个真实约束或真实流程，否则就是摆设。

---

## 1. 优先级分档

### A. 现在完成（本次已做，见 §3）

理由：这些是**一旦有外部访问就会暴露缺陷**的东西，且补的成本极低（每项 < 1 小时）。

| # | 项 | 解决什么 | 验收 |
|---|---|---|---|
| A1 | 许可证（MIT）+ 元数据字段 | 没有许可证 = 默认保留所有权利，公开仓库无法被合法使用 | `LICENSE` 存在；`pyproject`/`package.json` 有 license；GitHub 能识别 |
| A2 | 项目定位说明（已有 `PROJECT_CHARTER`）+ README 更新 | 访客 30 秒内判断"这是什么、完成到哪、能不能用" | README 首屏含状态、定位、许可证、快速开始 |
| A3 | 贡献规范 `CONTRIBUTING.md` | 外部人不知道从哪下手、提什么 PR 会被拒 | 含环境搭建、门禁命令、提交规范、PR 要求 |
| A4 | 安全策略 `SECURITY.md` | 安全项目没有漏洞披露渠道 = 严重缺陷 | 含范围/非范围、私下报告方式、响应预期 |
| A5 | 行为准则 `CODE_OF_CONDUCT.md` | issue/PR 出现冲突时没有处理依据 | 含期望行为、不可接受行为、处理流程 |
| A6 | Issue / PR 模板 | 收到的报告质量决定维护成本 | 模板强制要求复现步骤、阶段、验证输出 |
| A7 | CI（lint + test + build） | 没有 CI 就无法自证"测试是真的" | PR 上能看到两个 job 的结果 |
| A8 | 命名与结构约定 `CONVENTIONS.md` | 命名散落各处，越写越乱 | 目录/文件/代码/DB/API/分支/提交全覆盖 |
| A9 | 本地门禁 `scripts/check.sh` | CI 只在上传时跑，本地没有一致的门禁 | 一条命令运行本地检查，差异见 §4 |
| A10 | 版本记录 `CHANGELOG.md` | 面试官/访客想知道"什么时候做了什么" | Keep a Changelog 格式，含已知限制 |

### B. 模块开发阶段再补（现在做会变成空壳）

| # | 项 | 为什么推迟 | 触发时机 |
|---|---|---|---|
| B1 | 覆盖率门槛（`--fail-under`） | 现有记录不足以确定阈值 | P5 完成后收集核心链路基线，P8-01 根据 [分层报告](TEST_PLAN.md#81-后端pytest) 确定数值 |
| B2 | `CODEOWNERS` | 单人项目，指给自己没有意义 | 有第二个贡献者时 |
| B3 | Dependabot / Renovate | 已推送到 GitHub，版本更新 PR 暂缓 | 仓库推到 GitHub 且 P1 完成 |
| B4 | Release / tag 流程（release-please 等） | 还没有可发布的东西 | 第一次对外"可用版本"（预计 P5 后） |
| B5 | 架构图/截图/演示 GIF 进 README | 现在只有骨架，截图没有信息量 | P3/P5 有可演示链路后 |
| B6 | 英文 README | 春招面向国内，当前中文更有效 | 若要投外企/远程岗位 |
| B7 | 性能基准与压测报告 | 无数据，不能先写结论 | P8（`TEST_PLAN.md` §6） |
| B8 | GitHub Pages 文档站 | 文档是给开发者看的，`docs/` 已够 | 文档 > 20 份时再考虑 |

### C. 必须由人在 GitHub 界面完成（脚本无法代做）

| # | 项 | 说明 |
|---|---|---|
| C1 | 仓库描述 + topics | **描述已完成；topics 待补**：`syslog` `fastapi` `redis-streams` `multi-tenant` `security-logging` `portfolio` |
| C2 | 分支保护 | **已完成（Rulesets，2026-12-10）**：见下 §1.1 |
| C3 | Private vulnerability reporting | **已完成**：Security 页显示 `Private vulnerability reporting · Installed` |
| C4 | Secret scanning + Push protection | **Secret scanning alerts 已 Enabled**（公开仓库默认开启）；Push protection 同为公开仓库默认开启，未单独核验 |
| C5 | Issue 模板生效验证 | **已完成**：新建 issue 页面只出现 Bug / Feature 两个模板，无空白 issue |
| C6 | Dependabot alerts（可选） | 建议开启（只告警、不提 PR）；**Dependabot version updates 保持关闭**，避免 PR 噪音 |

### 1.1 分支保护的实际配置与验证（2026-12-10）

GitHub 现有两套并行机制：经典 **Branch protection rules**（Settings → Branches）与新版 **Rulesets**（Settings → Rules → Rulesets）。本项目采用 **Rulesets**。

配置结果：

| 字段 | 值 |
|---|---|
| Ruleset 名称 | `main` |
| Enforcement status | **Active** |
| Target branches | `main`（Applies to 1 target） |
| Bypass list | 空（管理员也不能绕过） |
| Rules | 4 条：Require a pull request / Require status checks / Restrict deletions / Block force pushes |
| Required checks | `backend (py3.11)`、`backend (py3.12)`、`backend (py3.13)`、`frontend` |

**历史验证记录**　2026-12-10 的直推被服务端拒绝。以下为当时输出，日常备份只推送工作分支。

```text
$ git push origin main
remote: error: GH013: Repository rule violations found for refs/heads/main.
remote: - Changes must be made through a pull request.
remote: - 4 of 4 required status checks are expected.
 ! [remote rejected] main -> main (push declined due to repository rule violations)
```

**踩过的三个坑（按出现顺序）**：

| # | 现象 | 真因 |
|---|---|---|
| 1 | 改完设置直接 push 成功 | 规则未保存（按钮在页面最底部，中途没有浮动保存条） |
| 2 | 保存后 push 仍成功 | **Target branches 为空**（"Applies to 0 targets"），规则存在但不覆盖任何分支，静默 no-op |
| 3 | 用 `git push --dry-run` 验证 | dry-run 不触发服务端 pre-receive 钩子，返回假"成功" |

**教训**：验证保护类配置，唯一可靠的方法是**让系统拒绝你一次**；`--dry-run`、界面截图、"看起来勾上了"都不算证据。

---

## 2. 目录与命名约定（摘要）

完整规则见 [CONVENTIONS.md](CONVENTIONS.md)，这里只列**最容易犯的三类错**：

| 场景 | 错误做法 | 正确做法 |
|---|---|---|
| 新建文件 | 随手放 `backend/app/utils.py` | 按职责放 `core/`（基础设施）或 `modules/`（领域） |
| 命名 | `test_final_v2.py`、`tmp.py`、中文文件名 | `test_<对象>.py`；临时文件不入库 |
| 提交 | `update`、`fix bug`、一次提交改 20 个文件 | `feat(p3): ...`，一个提交一件事 |

---

## 3. 本次实际落地清单（可核对）

| 文件 | 作用 |
|---|---|
| `LICENSE` | MIT |
| [README.md](../README.md) | 标出应用日志已验证的[输入边界](TEST_PLAN.md#日志输入边界验证)，链接[独立进程启停实测](TEST_PLAN.md#独立进程启停验证)，区分已验的 [HTTP 日志](TEST_PLAN.md#http-输出验证)与待验的部署端口和代理 |
| `CONTRIBUTING.md` | 环境、[启动预检复验](TEST_PLAN.md#启动预检验证)、[容器健康复验](TEST_PLAN.md#容器健康验证)、[分阶段启动验证](TEST_PLAN.md#分阶段启动验证)、[资源与中断验证](TEST_PLAN.md#资源与中断验证)、门禁、提交、PR 要求、会被拒的 PR 类型 |
| `SECURITY.md` | 漏洞范围/非范围、私下报告、响应预期、安全基线 |
| `CODE_OF_CONDUCT.md` | 期望/禁止行为、处理流程（改编自 Contributor Covenant 2.1） |
| `CHANGELOG.md` | 0.1.0（P0）/ 0.2.0（门面）/ Unreleased |
| `.github/workflows/ci.yml` | backend（ruff + pytest，3.11/3.12/3.13 矩阵）· frontend（typecheck/format/build） |
| `.github/ISSUE_TEMPLATE/{bug_report,feature_request}.yml` + `config.yml` | 结构化 issue，禁止空白 issue |
| `.github/pull_request_template.md` | 阶段、调用方影响、数据/接口变化、正反例证据、7 项自查 |
| `docs/CONVENTIONS.md` | 目录职责、文件/代码/DB/API/环境变量命名、分支与提交 |
| `docs/OPEN_SOURCE_BASELINE.md` | 本文（方案 + 状态 + 手动清单） |
| `scripts/check.sh` | 本地门禁，含本地隐私扫描；`--full` 额外跑前端构建 |

配套修复（都是上一轮审计发现的问题）：

- `pyproject.toml` 补 `license` / `readme` / `authors` / `keywords` / `classifiers` / `urls`，版本升至 0.2.0
- `frontend/package.json` 补 `license` 与 `engines.node`
- `docker-compose.yml` 的 `POSTGRES_PASSWORD` 改为**必填**（`${VAR:?提示}`），未设置直接报错，不再静默使用弱口令
- 历史模板使用 `change_me_before_first_run`。现改为[两份模板](../README.md#1-配置)且密码留空。开发启动前须分别设置，旧占位值无法通过[受控预检](TEST_PLAN.md#开发凭证验证)。在线迁移另用进程环境。
- `.gitignore` 补 `*.pem` / `*.key` / `secrets/` / `.hypothesis/` 等
- `scripts/*.sh` 补执行位（`100755`），Linux/macOS 可直接 `./scripts/check.sh`
- 空目录补 `.gitkeep`（`deploy/prometheus`、`deploy/grafana`、`collector/syslog` 等），使 clone 后结构与文档一致
- 分支从 `master` 重命名为 `main`（与 CI 触发分支、GitHub 默认分支一致）

---

## 4. 门禁说明

| 位置 | 命令 | 覆盖 |
|---|---|---|
| 本地（快） | `./scripts/check.sh` | **PII/凭证扫描（工作区 + 全部历史）**、ruff lint + format、pytest `-m unit`、前端 typecheck + prettier |
| 本地（全） | `./scripts/check.sh --full` | 上述 + 前端构建 |
| 本地排查 | `./scripts/check.sh --no-pii` | 只用于排查误报，不作为提交前检查通过的依据 |
| CI | `.github/workflows/ci.yml` | lint + test + build，Python 3.11/3.12/3.13 三版本（**不含 PII 扫描**：名单是本机文件，CI 无法也不能携带） |
| 未纳入 CI | [独立 PostgreSQL 测试](TEST_PLAN.md#81-后端pytest)，显式指定 `--pg-bin` | 本机临时实例验证分权、模式 A 事务边界与模式 B 提交对照，单独记录实测结果 |
| 未纳入 CI | [隔离探活命令](TEST_PLAN.md#环境与代理用例)，显式提供两份测试文件 | 需要真实 PG/Redis，执行后将结果写入 `TEST_PLAN.md` |

**本地扫描范围**　自定义名单仅保存在本机。当前 CI 不执行 `check.sh` 的隐私或凭证扫描。缺少前端依赖时本地脚本会跳过前端检查，核对结果时须查看各项实际输出。

**协作与备份**　按 [AGENTS.md §0](../AGENTS.md#0-分工与职责) 分工和评审，按 [§4](../AGENTS.md#4-单个任务的工作流) 在授权内推进一轮。贡献者按[本地检查说明](../CONTRIBUTING.md#3-提交前必须通过)隔离运行目录。主代理复验关键行为和反例，按[每轮备份](CONVENTIONS.md#43-每轮备份)核验暂存内容和远端工作分支。推送成功、CI 通过、人工验收分开记录。

**会话移交**　按[恢复规则](../AGENTS.md#11-会话恢复与交接)确认整合负责人、工作区差异和验证依据。临时检查点不得含秘密或进入提交，不能代替验收证据。

**实施教学**　主代理按[开发会话交接](learning-notes/README.md#开发会话交接)每轮讲一个实际问题，按阶段与模块归档。交付时用任务号和技术层说明位置，直接链接到该节。导读先展示直观写法的失败，再用贴近源码的中文注释讲明原因、结果和限制。每课附思考题与参考答案，工程证据和学员理解分别验收。

**为什么集成测试不进 CI**：GitHub Actions 起 service container 能做，但会增加 CI 复杂度与时长，且当前阶段收益低于成本。等 P5（消息可靠性）有真实集成需求时再评估——这条本身就是个待决项，记在这里而不是假装已经解决。

---

## 5. 验收（自己核对一遍）

```bash
./scripts/check.sh          # 全绿
git ls-files -s scripts/*.sh   # 应为 100755
git ls-files | grep -c LICENSE  # 应为 1
python -c "import tomllib;d=tomllib.load(open('pyproject.toml','rb'));print(d['project']['license'])"
```

2026-12-13 已核对 [PR #2 和 main 的 CI 成功记录](TEST_PLAN.md#83-ci)。这两次运行仅验证 §4 的 CI 项。GitHub 后台状态沿用 §1 的 C1–C6 记录。

---

## 6. 未验证 / 遗留

| 项 | 原因 | 何时验证 |
|---|---|---|
| 仓库 topics | C1 尚未补齐 | 按 §1 清单核对 |
| `docker compose config` 对必填变量的报错行为 | 本机无 Docker | 在隔离目录用两份合成配置按[部署说明](../deploy/README.md#开发环境故障恢复)仅运行静默配置检查，缺 `POSTGRES_PASSWORD` 时应失败，补齐后应成功。禁止展示展开结果 |
| Push protection | C4 尚未单独核验，分支保护已有 §1.1 的验证记录 | 在仓库后台单独确认 |
| 覆盖率 | [本地分层报告](TEST_PLAN.md#后端分层覆盖率)已验，CI 未设阈值 | P5 后收集基线，P8-01 定门槛 |

## 变更记录

| 日期 | 版本 | 变更 |
|---|---|---|
| 2026-12-31 | V1.21 | 对齐本地检查与 PR 证据要求，CI 运行范围不变。 |
| 2026-12-30 | V1.20 | 补充移交时的整合职责和证据要求。 |
| 2026-12-29 | V1.19 | 同步计划内任务授权、技术冲突评审和裁决职责。 |
| 2026-12-27 | V1.18 | 登记按开发任务定位学习导读和检查证据的交接要求。 |
| 2026-12-27 | V1.17 | 使用受保护的启动入口，更新故障报告示例、静默校验及归属测试。 |
| 2026-12-27 | V1.16 | 同步分阶段启动受控回归入口，CI 不变 |
| 2026-12-27 | V1.15 | 同步容器健康验证入口，CI 范围不变 |
| 2026-12-27 | V1.14 | 登记启动预检的本地复验入口，真实 Docker 仍待验 |
| 2026-12-26 | V1.13 | 同步开发配置切换及受控测试入口，CI 范围不变 |
| 2026-12-26 | V1.12 | 同步 HTTP 日志验证与复验说明 |
| 2026-12-24 | V1.11 | 同步四进程启停的验证和复验入口 |
| 2026-12-24 | V1.10 | 同步教学规范，保留协作分工和验证要求 |
| 2026-12-22 | V1.9 | 同步 README 的日志单测范围和贡献指南复验入口，CI 范围不变 |
| 2026-12-22 | V1.8 | 同步实施阶段注释与逐行导读要求，评审和验证要求不变 |
| 2026-12-20 | V1.7 | 更新本地覆盖率报告状态，CI 范围和阈值计划不变 |
| 2026-12-20 | V1.6 | 同步按风险分工、独立评审与整合验证要求 |
| 2026-12-19 | V1.5 | 单列本机独立 PostgreSQL 测试，CI 范围不变 |
| 2026-12-18 | V1.4 | 更新手动探活入口，CI 范围不变 |
| 2026-12-16 | V1.3 | 明确工作分支备份与门禁、CI 和人工验收的边界，保留主干保护历史证据 |
| 2026-12-13 | V1.2 | P0.6-06-A 按已确认的覆盖率计划修订 B1，移除预设的 60% 起点，现行 CI 不变 |
| 2026-12-13 | V1.1 | P0.6-01 补 CI 证据，核对本地门禁与后台设置余项。 |
| 2026-12-10 | V1.0 | 首次建立：优先级 A/B/C 分档、落地清单、门禁说明、验收方式、未验证项 |
