# frontend —— 管理界面

> 状态：**未实现**（P0 骨架，P1 起逐模块实现）
> 上级：[README](../README.md)　｜　接口契约：[API_SPEC](../docs/API_SPEC.md)　｜　页面需求：[PRODUCT_PLAN §11](../docs/PRODUCT_PLAN.md)

## 职责

Vue 3 + TypeScript + Element Plus + Pinia + Vite 的管理界面，覆盖计划书 §11.1 的 16 个页面。

## 边界（越界即错）

- **前端不做权限终判**。隐藏菜单只是体验优化，权限由后端执行。前端不得自己拼接 `tenantId` 决定数据范围。
- **不直连数据库 / Redis**，只调 `/api/v1`。
- **不展示密钥明文**，只展示"已配置"与指纹。
- **不把三种状态合并展示**：设备状态 / 处理状态 / 投递状态必须分开。

## 优先页面（服务于业务闭环）

1. 租户与设备管理
2. 解析模板测试器（原文 → 解析字段 → 映射结果 → 校验错误 四段展示）
3. 原始日志与标准事件对照
4. 数据质量看板
5. 投递失败与重试记录

## 鉴权实现约定（`DEC-006` `DEC-007` `DEC-010`）

完整论证见 [ADR-001](../docs/adr/ADR-001-refresh-single-flight.md)。这里只写**必须照着做**的部分。

### 令牌存放

| 项 | 做法 |
|---|---|
| Access Token | 只放**内存**（Pinia store），不写 localStorage / sessionStorage；刷新页面即静默刷新一次 |
| Refresh Token | 由 HttpOnly Cookie 承载，前端**读不到、也不得尝试读取**；任何接口都不传 refresh 明文 |
| CSRF | 读非 HttpOnly 的 `csrf_token` Cookie → 写入请求头 `X-CSRF-Token`，仅 `/auth/refresh` `/auth/logout` 需要 |

### 四层协调（缺一层就是没实现）

| 层 | 实现位置 | 要求 |
|---|---|---|
| L1 同标签单飞 | `src/auth/refresh.ts` | 模块级 `refreshPromise`，所有 401 共用；成功后 `generation++` |
| L2 跨标签互斥 | `src/auth/coordinator.ts` | `navigator.locks.request('secdata-hub:auth:refresh', {mode:'exclusive'}, fn)` |
| L3 结果广播 | `src/auth/channel.ts` | `BroadcastChannel('secdata-hub:auth')`，广播 `{type:'refreshed', generation, accessToken, expiresAt}` 与 `{type:'logout', reason}` |
| L4 降级 | 同 L2 文件 | 无 Web Locks → 意向广播 + `localStorage` 时间戳 + 40–120ms 抖动；两者均无 → 仅 L1 + 0–300ms 抖动，并 `console.warn` + 上报 |

**拿锁后必须先复核 `generation`**：若已被其它标签刷新过，直接采用广播来的 access token，**不要再发请求**——否则会变成"串行地各自轮转一遍"。

### 失败处理

| 情况 | 动作 |
|---|---|
| `AUTH_TOKEN_EXPIRED` | 触发刷新 → 重放原请求**一次**；再 401 则登出 |
| `REFRESH_TOKEN_INVALID` / `EXPIRED` / `REVOKED` | 清空会话 → 跳登录页，**不重试** |
| `REFRESH_TOKEN_REUSED` | 同上 + 提示"会话异常，请重新登录"；**禁止任何自动重试** |
| `CSRF_TOKEN_INVALID` | 不重试，提示并刷新页面（多半是 Origin/Cookie 配置问题） |
| 刷新时网络失败 | 清理 `refreshPromise`、释放锁，**不缓存失败**；UI 不能卡在 loading |

### 文件结构（P1 建）

```
src/auth/session.ts       accessToken / expiresAt / generation 的内存态
src/auth/refresh.ts       L1 单飞 + 取锁 + 复核 + 重放
src/auth/coordinator.ts   L2 Web Locks / L4 降级软锁
src/auth/channel.ts       L3 BroadcastChannel 编解码
src/auth/http.ts          fetch 封装：注入 Bearer / CSRF、401 拦截
```

### 测试（`DEC-011`）

| 类型 | 运行器 | 位置 | 说明 |
|---|---|---|---|
| 纯逻辑单测 | **Vitest** | `src/**/*.spec.ts` | 世代复核、重试上限、错误码映射、消息编解码 |
| E2E | **Playwright（Chromium）** | `e2e/` | 登录/刷新真实流程、多标签并发、降级路径、Cookie 属性 |

```bash
npx playwright install chromium      # 首次
npx playwright test                  # 全部（V1 只要求 chromium project 绿）
npx playwright test --headed         # 观察并发时序
```

硬性要求：跨标签用例**必须同一个 `browserContext` 开多个 `page`**（两个 context 会因 Cookie / Web Locks 隔离而假通过）。详见 [ADR-002](../docs/adr/ADR-002-playwright-browser-e2e.md)。

### 禁止

- 把 refresh token 或 access token 存进 `localStorage` / `sessionStorage` / Cookie（可读）。
- 多个请求各自独立刷新；**只做同标签单飞就宣称支持多标签**。
- 在 `REFRESH_TOKEN_REUSED` 后自动重试或"悄悄重新登录"。
- 依赖开发环境 HTTP 的行为上线：非 HTTPS 时 Web Locks 不存在，会直接落到降级模式。

## 关键约定

- 列表一律分页；事件大列表不一次加载全部。
- 模板编辑支持"未保存即测"（`overrideConfig`）。
- 危险操作（停用租户、删目标、手动重试、发布模板）二次确认。
- 时间按用户时区展示，接口传 UTC。
- 表单错误提示对应后端错误码，不自己编文案逻辑。

## 待实现清单

见 [DEVELOPMENT_PLAN](../docs/DEVELOPMENT_PLAN.md) P0-07 与各阶段的前端任务。
