# ADR-002 浏览器端 E2E 测试采用 Playwright（V1 优先 Chromium）

> 文档版本：V1.1
> 文档状态：设计草案（未实现）
> 最后更新：2026-12-27
> 上级索引：[INDEX.md](../INDEX.md)

> 决策状态：**已接受（Accepted）**
> 决策编号：`DEC-011`（登记于 [ARCHITECTURE.md](../ARCHITECTURE.md) §11.2）
> 决策日期：2026-12-08
> 影响阶段：P1（认证并发用例首次使用）、P8（CI 与回归）
> 关联：`DEC-010` / [ADR-001](ADR-001-refresh-single-flight.md)、[TEST_PLAN.md](../TEST_PLAN.md) §3.1 §7.1 §8、[DEPENDENCIES.md](../DEPENDENCIES.md)

---

## 1. 背景

`DEC-010` 把"多标签页并发刷新"的正确性交给客户端协调层（Web Locks 互斥 + BroadcastChannel 广播 + 降级软锁）。这套机制的关键性质**只在真实浏览器里存在**：

- Web Locks 是浏览器内部的锁管理器，`jsdom` 与 Node 都没有实现。
- BroadcastChannel 在 jsdom 中最多是桩实现，不提供跨页面的真实消息投递。
- Cookie 的 `HttpOnly` / `SameSite` / 跨页面共享语义由浏览器实现，测试环境无法模拟。

结果是：`TC-AUTH-023~032` 中的跨标签用例（`TC-AUTH-026~030`）与专项验收 A5/A6，**无法用单元测试环境证明**。

## 2. 决策

采用 **Playwright** 作为前端 E2E 测试框架，作为正式开发与测试依赖纳入基线。

| 项 | 决定 |
|---|---|
| 框架 | Playwright（`@playwright/test`） |
| 浏览器范围 | **V1 只要求 Chromium**（`chromium` 一个 project 必须绿） |
| 其他浏览器 | WebKit / Firefox 的 project 可预置但**不纳入 V1 验收**；加跑属增强，不加不阻塞 |
| 职责边界 | Playwright **只测前端 E2E**；后端单元/集成测试继续由 **Pytest** 负责，两者不互相替代 |
| Mock 政策 | 跨标签并发与降级路径（A5/A6）**必须真实浏览器结果**，禁止用 Mock/stub 替代后宣称通过 |
| 运行形态 | 本地 headless 可跑；CI 用官方镜像或 `playwright install --with-deps chromium` |
| 执行时机 | 不作为 P0 内容。P1-21 引入配置与首批用例，P8 纳入回归 |

### 2.1 必须用「同一 context 多 page」，不能用「多 context」

这是本 ADR 最容易写错的一点，直接决定测试是有效还是假通过：

| 写法 | 结果 |
|---|---|
| 一个 `browserContext`，`context.newPage()` ×2 | **正确**。两个页面共享 Cookie jar、共享同源 Web Locks 锁管理器、BroadcastChannel 可互通 —— 这才是"多标签页" |
| 两个 `browserContext`，各一个 page | **错误**。context 之间是隔离的存储分区：Cookie 不共享、锁不共享、BC 不通。两个页面各自刷新各自的会话，永远不会触发"同一 refresh 被用两次"，测试必然"通过"但什么都没验证 |
| 两个 `browser` 实例 | 同上，隔离更彻底 |

因此：**跨标签用例必须在同一 context 内开页**。同一 context 内多 page 共享锁管理器这一点，是 `TC-AUTH-026` 能成立的前提。

### 2.2 为什么不用 Vitest + 伪造 BroadcastChannel

| 方案 | 问题 |
|---|---|
| Vitest + jsdom + 伪造 `BroadcastChannel` / `navigator.locks` | 测的是"我们自己的假实现"，真实浏览器的锁排队、异常传播、页面销毁释放锁等行为全测不到。A5/A6 无法通过 |
| 纯手工双标签验证 | 不可重复、不可进 CI、无法做回归；出问题无法定位是代码还是手抖 |
| Cypress | 也能做，但多标签场景（同一 context 多 page）支持不如 Playwright 直接；Playwright 的多 context/page 模型与浏览器调试协议更贴近本场景 |
| Puppeteer | 与 Playwright 能力接近但测试运行器/报告/并行需自己拼 |

## 3. 后果

**正向**

- A5/A6 的验收有了可重复、可进 CI 的证据链。
- 后续所有需要真实浏览器语义的场景（CSRF Cookie 属性、`HttpOnly` 是否真不可读、跨标签登出同步）都能覆盖。

**代价**

- 引入首个前端测试运行器与新依赖（`@playwright/test` + Chromium 二进制约 150 MB）。
- CI 时间增加：浏览器安装 + 前端构建 + E2E 执行。需缓存浏览器，E2E 与单元测试分 job。
- 只覆盖 Chromium 意味着 **Safari / Firefox 的降级行为未被验证**（例如无 Web Locks 时的软锁路径在 Safari 旧版本上的表现）。这条必须写进已知限制，不能假装全浏览器都验证过。

## 4. 运行方式

> 按 DEC-012 使用 `npm`。下列步骤供浏览器测试落地后使用。

### 4.1 首次安装（本地）

```bash
cd frontend
npm install                        # 安装 @playwright/test
npx playwright install chromium    # 只装 Chromium（V1 范围）
# Linux 无图形环境或缺少系统库时：
npx playwright install --with-deps chromium
```

### 4.2 本地运行

```bash
cd frontend
npx playwright test                          # 全部 E2E（Chromium）
npx playwright test -g "TC-AUTH-02[3-9]"      # 只跑并发/降级相关
npx playwright test --headed                 # 观察模式，排查并发时序
npx playwright show-report                   # 打开 HTML 报告
```

前置：在隔离环境按[快速开始](../../README.md#3-依赖服务需要-docker)启动依赖、核验角色，再运行 `./scripts/dev.sh --with-api`。前端 dev server 由 Playwright 的 `webServer` 配置托管（P1-21 落地）。

### 4.3 CI 运行

```yaml
# 示意，P1-21/P8 落地为实际 workflow
- run: npm ci
- run: npx playwright install --with-deps chromium
- run: npx playwright test --project=chromium
- uses: actions/upload-artifact@v4
  if: always()
  with: { name: playwright-report, path: frontend/playwright-report/ }
```

要求：

- 浏览器缓存：按 `package-lock.json` 中 Playwright 版本做 cache key，避免每次重下。
- 失败必须留证据：trace / screenshot / video 在失败时开启（`trace: 'on-first-retry'`），否则并发时序问题无法复盘。
- 单元测试（Pytest、Vitest）与 E2E 分 job，E2E 失败不得被单元测试的绿灯掩盖。

## 5. 验收要求（与 TEST_PLAN §7.1 对齐）

1. `TC-AUTH-026` `TC-AUTH-027`（跨标签互斥与复用）必须在 **Chromium 真实浏览器**中通过，且断言"刷新网络请求计数 = 1"。
2. `TC-AUTH-029` `TC-AUTH-030`（降级路径）必须通过在页面初始化前移除 `navigator.locks` / `BroadcastChannel` 的方式验证，**不得**改业务代码开关来"模拟"。
3. `TC-AUTH-028`（跨标签登出同步）必须用同一 context 的两个 page 验证。
4. A5/A6 的验收记录必须附 Playwright 报告（或 CI 运行链接），Mock 环境下的通过不计入。

## 6. 仍未解决 / 已知限制

1. **只覆盖 Chromium**：Safari 与 Firefox 的真实并发与降级行为未验证。若客户环境明确使用其中某一种，需在 P8 增加对应 project。
2. **非安全上下文（HTTP）不在 E2E 覆盖范围**：Playwright 默认以 `localhost` 运行，属于 secure context，因此**测不到"HTTP 部署下 Web Locks 缺失"的真实场景**，该场景只能靠 §5 第 2 条的人工注入验证。
3. **CI 资源**：浏览器安装与 E2E 并行度会显著拉长流水线，需在整个 V1 周期内控制 E2E 用例数量（只覆盖关键路径，不做穷举）。
4. **环境依赖**：启动脚本的受控验证不能代替真实浏览器和前端代理验收。

---

## 变更记录

| 日期 | 版本 | 变更 |
|---|---|---|
| 2026-12-27 | V1.1 | 同步开发启动入口及 npm 选择，区分已接受的决策与待实现的测试 |
| 2026-12-08 | V1.0 | 首次建立：确认 Playwright 为正式依赖，V1 只要求 Chromium；明确"同一 context 多 page"写法；确立 Mock 不得替代 A5/A6；给出本地/CI/安装方式与已知限制 |
