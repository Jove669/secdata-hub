# 命名与结构约定

> 文档版本：V1.3
> 文档状态：部分实现
> 最后更新：2026-12-30
> 上级索引：[INDEX.md](INDEX.md)　｜　规则来源：[AGENTS.md](../AGENTS.md) §5

本文件把散落在各处的命名规则集中成一处，避免"每个文件各写一套"。**新增文件前先查这里；与本文件冲突的命名视为缺陷。**

---

## 1. 目录职责（先看这里再新建文件）

| 目录 | 只放什么 | 不放什么 |
|---|---|---|
| `backend/app/api/` | 路由、参数校验、响应组装 | SQL、业务分支、直接操作 ORM 出参 |
| `backend/app/services/` | 业务编排、事务边界、审计写入 | `Request` 对象、裸 SQL |
| `backend/app/repositories/` | 查询构造、数据访问 | 业务判断、权限决策 |
| `backend/app/models/` | ORM 模型、基类、Mixin | 迁移脚本、业务逻辑 |
| `backend/app/schemas/` | Pydantic 请求/响应模型 | 数据库实体 |
| `backend/app/core/` | 配置、日志、DB/Redis 连接、依赖注入 | 任何业务概念（它是四进程共享的） |
| `backend/app/modules/` | 领域模块（auth/tenant/device/…） | 跨领域的公共代码 |
| `collector/` | 接入、framing、来源识别、落库、入队 | 解析、下游转发 |
| `processor/` | 解析、映射、校验、隔离、ACK | 网络接收、下游发送 |
| `dispatcher/` | 路由、输出适配、重试、死信 | 重新解析、改事件内容 |
| `frontend/src/views/` | 页面级组件（路由目标） | 可复用组件 |
| `frontend/src/components/` | 可复用展示组件 | 直接调 API 的业务逻辑 |
| `frontend/src/auth/` | 令牌（内存）、单飞刷新、跨标签协调 | 业务页面 |
| `frontend/src/stores/` | Pinia 状态 | 持久化 token |
| `docs/` | 文档（见 `INDEX.md` 职责表） | 代码、截图作为唯一表达 |
| `deploy/` | compose、Dockerfile、监控配置 | 业务源码 |
| `scripts/` | 开发/运维脚本（幂等、可失败可重试） | 业务逻辑 |
| `sample-data/` | 脱敏日志样本、生成器、mock 下游 | 真实客户数据 |

**空目录不预建**：只有当该阶段确实要往里写文件时才创建，否则用 `.gitkeep` 并在目录 README 说明"计划中"。

---

## 2. 文件与目录命名

| 对象 | 规则 | 示例 |
|---|---|---|
| Python 包/模块 | `snake_case`，单词完整不缩写 | `parser_template/`、`raw_writer.py` |
| Python 测试 | `test_<被测对象>.py`，按层分目录 | `tests/unit/test_config.py` |
| Vue 组件（页面） | `PascalCase` + `View` 后缀 | `DeviceListView.vue` |
| Vue 组件（通用） | `PascalCase` | `StatusTag.vue` |
| TS 工具/模块 | `camelCase.ts` 或 `kebab-case.ts`（同一目录保持一致） | `formatTime.ts` |
| TS 测试 | `<被测>.spec.ts`（Vitest） | `refresh.spec.ts` |
| E2E 测试 | `<场景>.spec.ts`（Playwright，`frontend/e2e/`） | `auth-concurrency.spec.ts` |
| 迁移脚本 | `<4位序号>_<slug>.py` | `0002_add_users.py` |
| 顶层文档 | `UPPER_SNAKE.md` | `DATA_MODEL.md` |
| ADR | `ADR-<3位序号>-<kebab>.md` | `ADR-001-refresh-single-flight.md` |
| 学习专题 | `docs/learning-notes/<3位序号>-<kebab>.md`，跨阶段主题保留原编号 | `002-redis-streams-reliability.md` |
| 阶段导读 | `docs/learning-notes/<阶段>/<3位序号>-<模块>.md`。阶段号小写，小数点写成短横线。序号在阶段目录内递增，同模块按问题分节 | `p0-6/002-transaction-rollback.md`、`p1/001-users-tenants.md` |
| 脚本 | `kebab-case.sh` / `snake_case.py` | `check.sh`、`seed.py` |
| Docker/CI | `kebab-case.yml` | `docker-compose.yml`、`ci.yml` |

禁止：中文文件名、空格、大写混用（`DeviceList.vue` 除外）、`utils2.py`、`new/`、`temp/`、`test_final.py`。

---

## 3. 代码命名

### 3.1 Python

| 对象 | 规则 | 示例 |
|---|---|---|
| 类 | `PascalCase` | `Settings`、`RefreshToken` |
| 函数/变量 | `snake_case`，动词开头表行为 | `check_database()`、`enqueued_at` |
| 常量 | `UPPER_SNAKE` | `NAMING_CONVENTION`、`MAX_MESSAGE_BYTES` |
| 私有 | 单下划线前缀 | `_do_run_migrations` |
| 布尔 | `is_/has_/can_` 前缀 | `is_prod`、`retryable` |
| 时间字段 | 后缀表语义 | `created_at`、`received_at`、`event_time` |
| 异步函数 | 不强制 `async_` 前缀（`async def` 已表达） | `async def check_redis()` |

**禁止**：`data`、`info`、`tmp`、`obj`、`handle()`、`process()` 这类无信息量命名；禁止单字母变量（循环 `i` 与推导式除外）。

### 3.2 TypeScript / Vue

| 对象 | 规则 | 示例 |
|---|---|---|
| 组件 | `PascalCase` | `LoginView` |
| 组合式函数 | `useXxx` | `useAuthRefresh()` |
| 类型/接口 | `PascalCase`，不用 `I` 前缀 | `DeviceHealth` |
| 常量 | `UPPER_SNAKE` | `MAX_PAGE_SIZE` |
| 布尔 | `is/has/can` 前缀 | `isAuthenticated` |
| 事件 | `kebab-case` | `@update:model-value` |

### 3.3 数据库（详见 `DATA_MODEL.md` §1）

| 对象 | 规则 | 示例 |
|---|---|---|
| 表 | 复数 `snake_case` | `raw_events` |
| 字段 | `snake_case`，`_id` 结尾为外键 | `device_id` |
| 主键 | 统一 `id` | — |
| 索引 | `idx_<表>_<列缩写>` | `idx_raw_events_tenant_time` |
| 唯一 | `uq_<表>_<列>` | `uq_normalized_events_raw_event_id` |
| 外键 | `fk_<表>_<列>` | `fk_devices_tenant_id` |
| 检查 | `ck_<表>_<约束名>` | `ck_devices_status` |
| 状态字段 | `status` + `varchar` + `CHECK` | — |

### 3.4 API

| 对象 | 规则 | 示例 |
|---|---|---|
| 路径 | 小写 `kebab-case`，资源用复数 | `/api/v1/parser-templates` |
| 路径参数 | `camelCase` 占位 | `/devices/{deviceId}` |
| JSON 字段 | `camelCase` | `parserTemplateVersion` |
| 枚举值 | `snake_case` 小写 | `raw_persisted` |
| 错误码 | `UPPER_SNAKE`，稳定不变 | `REFRESH_TOKEN_REUSED` |
| 请求头 | 标准 `kebab-case` | `X-Request-Id`、`X-CSRF-Token` |

### 3.5 环境变量与配置

- `UPPER_SNAKE`，按域分组并在 `.env.example` 中用注释分段：应用 / API / 数据库 / Redis / 安全。
- 布尔用 `true/false`（不用 `1/0`）。
- 密钥类变量名必须能一眼看出敏感：`*_SECRET`、`*_PASSWORD`、`*_KEY`。
- 新增变量必须同时出现在 `.env.example` 与 `Settings`，否则视为未完成。

---

## 4. 分支与提交

### 4.1 分支

| 用途 | 命名 | 说明 |
|---|---|---|
| 主干 | `main` | 只接受 PR 合入，不允许直接 push（仓库公开后开分支保护） |
| 功能 | `feat/p1-auth-rotation` | `类型/阶段-短描述`，全小写连字符 |
| 修复 | `fix/p0-readyz-503` | |
| 文档 | `docs/open-source-baseline` | |
| 杂务 | `chore/ci-matrix` | |

分支存活期尽量 < 1 周；合并后删除。

### 4.2 提交

```
<type>(<scope>): <描述>

<可选正文：为什么这么做、放弃了什么>
```

| type | 用于 |
|---|---|
| `feat` | 新功能（对应某个阶段任务） |
| `fix` | 缺陷修复 |
| `docs` | 仅文档 |
| `test` | 仅测试 |
| `refactor` | 不改变行为的重构 |
| `chore` | 构建、依赖、脚本、杂务 |
| `ci` | CI 配置 |
| `perf` | 性能相关（须附基准数据，否则用 `refactor`） |

`scope` 用阶段号（`p0`/`p1`…）或模块名（`collector`、`api`、`docs`）。

**一个提交只做一件事**。禁止 `update`、`fix bug`、`修改`、`提交` 这类信息。

### 4.3 每轮备份

适用于项目负责人已授权的工作分支。外部贡献者推送到自己有权限的分支。只读轮次不创建空提交。

1. 开始前检查 `git status -sb`、当前分支及远端地址。提交前核对将要推送的提交范围。只暂存本轮文件和相关改动，保护已有暂存内容，禁止夹带其他人的工作。
2. 新文件先纳入暂存，核对 `git diff --cached`、`git diff --cached --check` 和工作区差异。确保提交内容与受检内容一致。执行本轮相关测试及 `./scripts/check.sh`，检查跳过项和隐私扫描结果。失败先修复并复验，不能把跳过当通过。

   验证后再核对实际内容，包括测试读取的配置、文档和新文件。同一提交下，已修改的文件再次编辑仍可显示 `M`。输入变化或无法确认一致时，按[会话恢复与交接](../AGENTS.md#11-会话恢复与交接)重验受影响部分，再核对暂存内容。

3. 每轮由主代理或指定提交人创建一个独立提交。只推送到已授权的远端工作分支，不直推 `main`、不强推、不自动合并。备份不等于 PR 审核或 CI 通过。
4. 用 `git rev-parse HEAD` 与 `git ls-remote --heads origin refs/heads/docs/design-review` 的完整提交号比对（示例中的远端和文档分支须替换为已核实的目标），两者一致才报告远端已核验。最后复查工作区。网络异常先查远端再重试，分支分叉先核对差异，不自动改写历史。未成功时报告本地提交号、远端状态和阻塞原因，后续先复查待推内容。

---

## 5. 文档命名与头部

每份文档固定四行头部：

```markdown
> 文档版本：V1.x
> 文档状态：设计草案（未实现） / 部分实现 / 已实现（与代码一致）
> 最后更新：YYYY-MM-DD
> 上级索引：[INDEX.md](INDEX.md)
```

- 版本只在**内容实质变化**时递增，纯错字修正不升版。
- 文档内引用其他文档用相对链接，不用绝对路径。
- 图表用 Mermaid，不贴图片作为唯一表达。
- 编号体系（`P*` / `TC-*` / `DR-*` / `DEC-*` / `OPEN-*` / `ADR-*`）定义在 `INDEX.md` §6，**不复用、不跳号**。

---

## 6. 禁止项（发现即为缺陷）

1. 在 `api/` 写 SQL，或在 `repositories/` 写业务分支。
2. 在 `frontend/` 拼接 `tenantId` 决定数据范围。
3. 把 token / 密码写进 `localStorage`、日志、URL。
4. 无容量上限的队列、无上限的重试。
5. 新增文件不登记到对应目录 README 或 `INDEX.md`。
6. 提交里混入格式化无关改动（会掩盖真实 diff）。
7. 用 `TODO` 代替任务拆分（进度进 `DEVELOPMENT_PLAN.md`，未定项进各文档「待决事项」）。
8. **提交真实姓名、私人邮箱、学号、手机号**：身份信息用 `Jove` 这类项目名，邮箱用 GitHub noreply；提交前跑 `./scripts/check.sh` 的 PII 扫描（同时检查历史）。
9. 把 `.pii-denylist` 提交进仓库——它是本机名单，入库等于换个地方泄露。

## 变更记录

- 2026-12-30 · V1.3 · 明确验证后输入变化时的复验要求。
- 2026-12-27 · V1.2 · 区分跨阶段专题编号与阶段内的模块文件名。
- 2026-12-16 · V1.1 · 增加单任务提交、工作分支备份、远端核验及异常处理。
