# 贡献指南

> 文档版本：V1.0
> 文档状态：部分实现
> 最后更新：2026-12-13
> 上级索引：[文档地图](docs/INDEX.md)

> 这是一个**求职作品集项目**（见 [docs/PROJECT_CHARTER.md](docs/PROJECT_CHARTER.md)），不是商业化产品。
> 欢迎 issue 与讨论，但合并请求会按"是否能被验证、是否守住边界"来审，而不是按功能多少。

---

## 1. 先读什么

按顺序读这四份，再动手：

1. [AGENTS.md](AGENTS.md) — 工作规则、红线、完成定义（**对人类贡献者同样适用**）
2. [docs/PROJECT_CHARTER.md](docs/PROJECT_CHARTER.md) — 项目定位与优先级
3. [docs/DEVELOPMENT_PLAN.md](docs/DEVELOPMENT_PLAN.md) — 当前阶段，别提交"未来阶段"的功能
4. [docs/CONVENTIONS.md](docs/CONVENTIONS.md) — 命名与提交规范

---

## 2. 开发环境

```bash
# 前置：Python >= 3.11、Node >= 20、Docker（可选，跑集成测试需要）

cp .env.example .env
python -m pip install -e ".[dev]"        # 四进程共用的分发包
python -m pytest -q -m unit              # 明确选择单元测试

cd frontend && npm ci                    # 前端依赖（用 ci 而非 install，保证与 lock 一致）
```

数据库与 Redis（需要 Docker）：

```bash
docker compose -f deploy/docker-compose.yml up -d postgres redis
./scripts/migrate.sh upgrade head
SECDATA_INTEGRATION=1 python -m pytest -m integration
```

## 3. 提交前必须通过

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

命中时 `check.sh` 会指出「工作区文件」或「历史提交」——**历史命中意味着改文件已经没用了，必须重写那条提交**。

误报可以在该行加 `pii-ignore` 注释跳过。

---

## 4. 提交规范

采用 [Conventional Commits](https://www.conventionalcommits.org/)，描述可用中文：

```
<type>(<scope>): <描述>

type:  feat | fix | docs | test | refactor | chore | perf | build | ci
scope: 阶段号（p0/p1…）或模块名（collector/processor/api/docs）
```

示例：

```
feat(p3): Syslog TCP framing 支持 octet-counting
fix(p0): alembic.ini 中文注释导致 Windows GBK 解码失败
docs: 补充 P0 交付说明与未验证清单
```

要求：

- 一个提交只做一件事，不把格式化、重构、功能混在一起
- 提交信息里**不要写"修复了一些问题"**这种无法检索的描述
- 不提交 `.env`、密钥、数据库 dump、`node_modules`
- 提交前确认 `git status` 里没有意外文件

---

## 5. 合并请求要求

PR 模板会要求你勾选这几项，逐条都真实：

- [ ] 改动范围与 `DEVELOPMENT_PLAN` 中**当前阶段**一致（不做"顺手"实现未来阶段的功能）
- [ ] 新增/修改的逻辑有测试，且**真实执行**过（贴实际输出，未运行的要写明原因）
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
