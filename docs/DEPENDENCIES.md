# 依赖清单

> 文档版本：V1.1
> 文档状态：**生效**（随依赖实际引入更新）
> 最后更新：2026-12-08
> 上级索引：[INDEX.md](INDEX.md)　｜　规则来源：[AGENTS.md](../AGENTS.md) §2.1

本文件是**第三方依赖的唯一登记处**。任何 `package.json` / `pyproject.toml` / `requirements.txt` 里的依赖，必须在此有对应行。**未登记即视为未获批**，代码审查可直接打回。

---

## 1. 登记规则

1. 新增依赖前：按 `AGENTS.md` §2.1 在方案中单独列出（用途、为什么现有依赖做不到、被否决的替代），等确认。
2. 确认后：先加到本文件，再改依赖文件。**顺序不能反**。
3. 每行必须写明"引入阶段"，避免 P0 就把 P8 的东西装进来。
4. 版本不在本文件硬编码——以 `backend/pyproject.toml` / `frontend/package-lock.json` 为唯一事实来源，本文件只记录**大版本或最低要求**。
5. 移除依赖时：删行，并在 §4 变更记录留一条（否则没人知道为什么少了一个）。
6. 许可证不明或 copyleft 的依赖，必须在备注中标注，交付前需法务确认（私有化商业产品）。

---

## 2. 后端运行时（Python）

| 依赖 | 用途 | 引入阶段 | 状态 | 备注 |
|---|---|---|---|---|
| setuptools ≥75 | 构建后端（`package-dir` 映射四包） | P0 | ✅ 已引入 | `DEC-012`；单分发包 |
| fastapi | 管理 API 框架 | P0 | ✅ 已引入 | 实测 0.136.1 |
| uvicorn | ASGI 服务器 | P0 | ✅ 已引入 | `[standard]` 附加 watchfiles 等 |
| pydantic | 请求/响应校验 | P0 | ✅ 已引入 | 实测 2.13.4 |
| pydantic-settings | 环境变量配置 | P0 | ✅ 已引入 | `extra="ignore"` |
| sqlalchemy | ORM（异步） | P0 | ✅ 已引入 | 实测 2.0.49；不混用第二套 ORM |
| alembic | 数据库迁移 | P0 | ✅ 已引入 | 唯一迁移工具 |
| asyncpg | PostgreSQL 异步驱动 | P0 | ✅ 已引入 | 实测 0.32.0 |
| redis（redis-py） | Redis 客户端（P0 仅探活） | P0 | ✅ 已引入 | 消息队列用法 P3/P5；封装在 `app/core/redis_client.py` |
| structlog | 结构化日志 | P0 | ✅ 已引入 | 生产 json / 本地 console |
| argon2-cffi | 密码哈希（argon2id） | P1 | 计划中 | `DEC-006` 配套 |
| pyjwt | Access Token 签发/校验 | P1 | 计划中 | 只签 access；refresh 用随机串 |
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
| typescript | 类型系统 | P0 | ✅ 已引入 | 5.7.x |
| vue-tsc | `*.vue` 类型检查（`--noEmit`） | P0 | ✅ 已引入 | 构建前门禁 |
| @types/node | `vite.config.ts` 所需的 Node 类型 | P0 | ✅ 已引入 | 缺它类型检查直接报 TS2688 |
| prettier | 代码格式化 | P0 | ✅ 已引入 | 行宽 100、双引号 |
| vitest | 前端单元测试（纯逻辑） | P1 | 计划中 | 只测纯函数/状态机，**不承担跨标签验收** |
| @playwright/test | 前端 E2E、真实浏览器多标签并发 | P1 | ✅ 已确认（`DEC-011`） | V1 只要求 Chromium；见 [ADR-002](adr/ADR-002-playwright-browser-e2e.md) |
| eslint | TS/Vue 静态检查 | P0-12 可选 | 待定 | 当前只有 prettier + vue-tsc；是否引入见 `P0_BASELINE.md` Q1 |

## 4. 测试与基础设施

| 项 | 用途 | 引入阶段 | 状态 | 备注 |
|---|---|---|---|---|
| pytest | 后端单元 + 集成测试 | P0 | ✅ 已引入 | **后端测试的唯一运行器**；P0 实测 14 passed / 3 skipped |
| pytest-asyncio | 异步用例（`asyncio_mode=auto`） | P0 | ✅ 已引入 | 需显式 `asyncio_default_fixture_loop_scope` |
| pytest-cov | 覆盖率 | P0 | ✅ 已引入 | 覆盖率门槛待 P8 定 |
| httpx | ASGI 内联测试客户端 | P0 | ✅ 已引入 | `ASGITransport`，不起真实端口 |
| ruff | Python lint + format | P0 | ✅ 已引入 | 替代 black+flake8+isort；需 `known-first-party` 声明四包 |
| Playwright Chromium 二进制 | E2E 浏览器 | P1 | ✅ 已确认 | 约 150 MB；CI 需缓存 |
| PostgreSQL 16 | 主数据库 | P0 | 计划中（compose 已定义） | 镜像 `postgres:16-alpine`，仅绑 127.0.0.1 |
| Redis 7 | Streams / 缓存 | P0 | 计划中（compose 已定义） | 镜像 `redis:7-alpine`，`appendonly yes` |
| Prometheus + Grafana | 指标与看板 | P7 | 计划中 | 镜像进 `deploy/` |

---

## 5. 分工边界（避免"两套测试互相甩锅"）

| 测试类型 | 运行器 | 负责 | 不负责 |
|---|---|---|---|
| 后端单元 / 集成 | **Pytest** | 解析器、权限、状态机、Redis 语义、数据库约束、API 出入参 | 浏览器行为、Cookie 实际属性、跨标签 |
| 前端单元 | **Vitest** | 纯函数、世代复核逻辑、重试上限 | 跨标签互斥（Mock 环境无真实锁） |
| 前端 E2E | **Playwright** | 登录/刷新真实流程、`TC-AUTH-023~032`、A5/A6 验收证据 | 后端业务逻辑（不替代 Pytest） |

三者的结果都要进 CI，**任一失败不得被其他绿灯掩盖**。

---

## 6. 变更记录

| 日期 | 变更 | 决策 |
|---|---|---|
| 2026-12-08 | P0 落地：Python 侧 10 项、前端 10 项、测试 5 项状态改为已引入；新增 setuptools / ruff / vue-tsc / @types/node / prettier 登记；补 eslint 为待定 | `DEC-012` / [P0_BASELINE.md](P0_BASELINE.md) |
| 2026-12-08 | 首次建立依赖清单；确认 `@playwright/test` + Chromium 为正式测试依赖（V1 只要求 Chromium） | `DEC-011` / [ADR-002](adr/ADR-002-playwright-browser-e2e.md) |
