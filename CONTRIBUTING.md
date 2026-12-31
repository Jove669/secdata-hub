# 贡献指南

> 文档版本：V1.18
> 文档状态：部分实现
> 最后更新：2026-12-31
> 上级索引：[文档地图](docs/INDEX.md)

> 这是一个**求职作品集项目**（见 [docs/PROJECT_CHARTER.md](docs/PROJECT_CHARTER.md)），不是商业化产品。
> 欢迎 issue 与讨论，但合并请求会按"是否能被验证、是否守住边界"来审，而不是按功能多少。

---

## 1. 先读什么

请依次阅读 [AGENTS.md](AGENTS.md)、[文档地图](docs/INDEX.md)、[项目章程](docs/PROJECT_CHARTER.md) 和[开发计划](docs/DEVELOPMENT_PLAN.md)，再查[命名与提交规范](docs/CONVENTIONS.md)及本次任务的专项文档。

每个提交聚焦一项已授权的任务。开发会话按 [AGENTS.md §4.1](AGENTS.md#41-方案与确认) 用“继续”启动计划内下一项。分工、独立只读评审和技术分歧处理遵守 [§0](AGENTS.md#0-分工与职责)。项目负责人保留范围判断、代码审查和最终验收权。所有贡献者遵守同一安全与验证要求，学习练习自愿参与。

多个 AI 会话共用工作区时，由一个开发会话整合。接手前按[恢复规则](AGENTS.md#11-会话恢复与交接)确认原会话已停写，核对差异归属和验证结果。

主代理按[开发会话交接](docs/learning-notes/README.md#开发会话交接)把每轮问题归到对应阶段和模块，标明任务号、技术层和验证状态。从实际调用和失败场景切入，把详细中文解释写在导读中对应语句的上方。源码保留关键判断和易错点的必要注释。每课给出验证依据、思考题和答案，外部贡献者无需另写教学材料。

---

## 2. 开发环境

```bash
# 前置：Python >= 3.11、Node >= 20、Docker（可选，用于 Compose 环境）

python -m pip install -e ".[dev]"        # 四进程共用的分发包
python -m pytest -q -m unit              # 明确选择单元测试

cd frontend && npm ci                    # 前端依赖（用 ci 而非 install，保证与 lock 一致）
```

从根目录运行 `python -m pytest -q -m unit backend/tests/unit/test_dev_preflight.py backend/tests/unit/test_dev_credentials.py backend/tests/unit/test_dev_health.py backend/tests/unit/test_dev_resources.py -W error` 可复验[参数和工具](docs/TEST_PLAN.md#启动预检验证)、[配置预检](docs/TEST_PLAN.md#开发凭证验证)、[容器健康判断](docs/TEST_PLAN.md#容器健康验证)与[分阶段启动和 API 就绪](docs/TEST_PLAN.md#分阶段启动验证)、[资源归属与中断重试](docs/TEST_PLAN.md#资源与中断验证)。这组单测需要 Bash，Windows 使用 Git for Windows 的 Git Bash。无需真实配置、Docker 或数据库。

启动开发服务前按[快速开始](README.md#快速开始)分别准备应用和初始化配置，保留已有文件和卷。在线迁移只向核准的独立进程提供专用凭证。集成测试另用隔离环境，禁止直接复用开发实例。

单独复验[应用日志输入边界](docs/TEST_PLAN.md#日志输入边界验证)可运行 `python -m pytest -q -m unit backend/tests/unit/test_safe_logging.py`。测试只使用合成数据，无需连接数据库。

[四进程启停测试](docs/TEST_PLAN.md#独立进程启停验证)使用当前环境中已可编辑安装的项目包。执行 `python -m pytest -q -m unit backend/tests/unit/test_process_startup.py -W error`，无需启动外部服务。排查失败时只使用合成配置。

[HTTP 日志复验](docs/TEST_PLAN.md#http-输出验证)运行 `python -m pytest -q -m unit backend/tests/unit/test_uvicorn_http.py -W error`。通过已连接的套接字运行 Uvicorn，覆盖 httptools 与 h11，无需开放端口。

[独立 PostgreSQL 测试](docs/TEST_PLAN.md#81-后端pytest)可直接使用可信的本机 PostgreSQL 16 二进制目录。显式开启集成测试并传入 `--pg-bin`，由夹具创建和回收临时实例，无需 Docker 或常驻数据库服务。

按[探活配置](docs/TEST_PLAN.md#81-后端pytest)核实目标后，使用独立登记和本次运行清单运行[三条探活](docs/TEST_PLAN.md#环境与代理用例)。

## 3. 提交前必须通过

每次本地测试在 Git 已忽略的任务目录下新建独立子目录。将本次进程的 `TEMP`、`TMP`、`TMPDIR` 指向其中的临时目录，并把 Pytest 的 `cache_dir` 指向另一个子目录。只改缓存位置仍可能在创建 `tmp_path` 时失败。多个任务各自分配，保留既有参数和测试范围。

例如，在仓库根目录的独立 PowerShell 进程中完成环境准备后，可在执行检查前运行以下设置。进程退出后设置失效。脚本不会自动做这一步。

```powershell
$run = "tmp/check-$([guid]::NewGuid().ToString('N'))"
$folder = New-Item -ItemType Directory -Path "$run/temp" -Force -ErrorAction Stop
$env:TEMP = $env:TMP = $env:TMPDIR = $folder.FullName
$env:PYTEST_ADDOPTS = "$env:PYTEST_ADDOPTS -o cache_dir=$run/cache"
```

两次修复依赖同一假设、仍在同一环节失败时，先核实这个假设。例如大量用例在 `setup` 阶段报错，可先用同一条用例只换临时目录复验。按 [AGENTS.md §4.2](AGENTS.md#42-实施) 查明原因后，仍须跑完对应检查。

从仓库根目录执行本地检查：

```bash
./scripts/check.sh
```

它等价于：

```bash
# 1) 隐私与凭证扫描（工作区已跟踪文件 + 全部历史提交）
# 2) ruff check / ruff format --check
# 3) pytest -m unit
# 4) 前端 vue-tsc --noEmit / prettier --check
```

前端依赖缺失时脚本会跳过相应检查，须核对各项输出。`--full` 还会执行前端构建。CI 运行后端三版本矩阵和前端类型、格式、构建检查，不含本地隐私扫描与真实数据库集成测试。详见 [门禁说明](docs/OPEN_SOURCE_BASELINE.md#4-门禁说明)。**CI 不绿不合并。**

### 3.1 隐私名单（首次克隆后建议配置一次）

扫描器会读仓库根目录的 `.pii-denylist`（**已被 `.gitignore` 排除，不入库**）：

```bash
cp .pii-denylist.example .pii-denylist
# 然后填入你的真实姓名、私人邮箱、学号等不希望公开的字符串
```

命中后先停止提交或推送。历史命中无法通过修改当前文件消除。按 [SECURITY.md](SECURITY.md) 私下处理，不擅自重写历史。

误报可以在该行加 `pii-ignore` 注释跳过。

---

## 4. 提交规范

遵循[分支与提交规范](docs/CONVENTIONS.md#4-分支与提交)，描述可用中文。

示例：

```
feat(p3): Syslog TCP framing 支持 octet-counting
fix(p0): alembic.ini 中文注释导致 Windows GBK 解码失败
docs(p0): 补充 P0 交付说明与未验证清单
```

要求：

- 一个提交只做一件事，不把格式化、重构、功能混在一起
- 提交信息里**不要写"修复了一些问题"**这种无法检索的描述
- 不提交 `.env`、`.env.postgres`、密钥、数据库 dump、`node_modules`
- 提交前确认 `git status` 里没有意外文件
- 按[每轮备份](docs/CONVENTIONS.md#43-每轮备份)检查后独立提交，推送有权限的工作分支并核验远端提交号。PR 合入仍需审查和 CI 通过。

---

## 5. 合并请求要求

PR 模板会要求你勾选这几项，逐条都真实：

- [ ] 改动范围与 `DEVELOPMENT_PLAN` 中**当前阶段**一致（不做"顺手"实现未来阶段的功能）
- [ ] 说明受影响的调用方与应保持的行为。新增或修改的逻辑有测试，贴出正反例的实际结果，未运行项写明原因。
- [ ] 文档已按 [AGENTS.md §5 同步矩阵](AGENTS.md#5-文档同步矩阵本仓库最重要的纪律)更新
- [ ] 没有引入未登记的新依赖（新依赖先登 `docs/DEPENDENCIES.md`）
- [ ] 没有削弱既有的安全约束（租户隔离、重放检测、失败分类等）

**什么样的 PR 大概率会被拒**：

| 类型 | 原因 |
|---|---|
| 提前实现后续阶段功能 | 破坏分阶段验收，也让当前阶段无法收敛 |
| 只加功能不加测试 | 项目原则：没有验证的代码等于没写 |
| 用 Mock 冒充集成测试 | 见 `TEST_PLAN.md` §1 |
| 重构无关模块 / 升级依赖 | 与本次目标无关，应单独开 PR |
| 放宽租户校验、加"临时"后门 | 红线，见 `AGENTS.md` §3 |

---

## 6. 报告问题 vs 报告漏洞

- 功能缺陷、文档错误、体验问题 → 用 issue 模板提（[Bug 报告](.github/ISSUE_TEMPLATE/bug_report.yml) / [功能建议](.github/ISSUE_TEMPLATE/feature_request.yml)）
- **安全漏洞 → 不要开公开 issue**，按 [SECURITY.md](SECURITY.md) 私下报告

---

## 7. 行为准则

参与本项目即表示同意遵守 [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)。

## 变更记录

- 2026-12-31 · V1.18 · 补充本地运行目录隔离、失败定位和评审证据示例。

- 2026-12-30 · V1.17 · 说明同一工作区的会话移交边界。

- 2026-12-29 · V1.16 · 说明开发会话的逐轮授权与冲突评审职责。

- 2026-12-27 · V1.15 · 更新模块导读的归档方式和任务定位。
- 2026-12-27 · V1.14 · 加入资源归属、冲突和中断重试复验命令。
- 2026-12-27 · V1.13 · 补记开发启动回归命令覆盖的就绪和时限判断。
- 2026-12-27 · V1.12 · 补充容器健康判断的受控回归命令。
- 2026-12-27 · V1.11 · 更新启动预检与凭证回归命令。
- 2026-12-26 · V1.10 · 分开受控单测与真实启动，避免覆盖本地配置。
- 2026-12-26 · V1.9 · 补充真实 HTTP 协议日志的复验入口。
- 2026-12-24 · V1.8 · 补充隔离验证四进程启停的命令。
- 2026-12-24 · V1.7 · 更新导读的教学方式与源码注释边界。
- 2026-12-22 · V1.6 · 补充运行日志单元测试的复验入口。
- 2026-12-22 · V1.5 · 说明主代理负责源码导读与关键逻辑注释。
- 2026-12-20 · V1.4 · 同步高风险任务的独立只读评审要求。
- 2026-12-19 · V1.3 · 区分本机 PostgreSQL 临时实例和 Compose 的运行条件。
- 2026-12-18 · V1.2 · 分开开发启动与隔离探活的命令入口。

- 2026-12-16 · V1.1 · 同步协作分工和工作分支备份要求，统一引用提交规范。
