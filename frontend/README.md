# frontend —— 管理界面

> 文档版本：V1.13
> 文档状态：部分实现
> 最后更新：2026-12-16
> 上级索引：[README](../README.md)　｜　接口契约：[API_SPEC](../docs/API_SPEC.md)　｜　页面需求：[PRODUCT_PLAN §11](../docs/PRODUCT_PLAN.md)

Vite、Vue、Pinia 和路由骨架已落地，登录和首页均为占位页。P1 起实现认证与业务页面。

## P0 开发代理验收（未运行）

[开发配置](vite.config.ts) 将 `/api` 转到 `http://localhost:8000`。确认本次 backend 可用后，在 `frontend/` 执行 `npm ci` 与 `npm run dev -- --strictPort`。核对实际监听 5173，端口冲突时先查归属。`/healthz`、`/readyz` 只直连 8000。

按 [TC-ENV-004~005](../docs/TEST_PLAN.md#环境与代理用例) 从 8000 和 5173 分别请求 `GET /api/v1/tenants`。P0 均预期后端 404。用不同请求 ID 核对各自返回头、错误 JSON 和后端日志，再验证后端不可用与恢复。前端 HTML 或仅有 404 状态码无法证明转发成功。P1 接入业务路由时按授权契约复验，浏览器验收另按 ADR-002 执行。

## V1 目标职责

Vue 3 + TypeScript + Element Plus + Pinia + Vite 的管理界面，覆盖计划书 §11.1 的 16 个页面。

## 边界（越界即错）

- **权限终判由后端执行**。菜单按目标租户的权限展示。`/auth/me` 权限并集只用于界面提示，不能据此扩大范围。
- **不直连数据库 / Redis**，只调 `/api/v1`。
- 密码和下游密钥只在提交时使用，下游只显示配置状态，不展示指纹。Webhook 凭证不得回读或拼入管理端链接。
- **不把三种状态合并展示**：设备状态 / 处理状态 / 投递状态必须分开。

## 优先页面（服务于业务闭环）

1. 租户与设备管理
2. 解析模板测试器（本地输入、过滤后的解析字段、映射结果与校验错误）
3. 原始日志与标准事件对照
4. 数据质量看板
5. 投递失败与重试记录

## 鉴权实现约定（`DEC-006` `DEC-007` `DEC-010`）

完整论证见 [ADR-001](../docs/adr/ADR-001-refresh-single-flight.md)。这里只写**必须照着做**的部分。

### 租户选择（[ADR-003](../docs/adr/ADR-003-tenant-authorization-context.md)，P1 计划）

- 每个标签页独立选择授权租户，未选时不发单租户请求。按 API_SPEC §1.6 在路径或查询参数传目标，按资源 ID 的请求遵守端点表，不在请求体声明租户归属。
- 缓存按账号和租户隔离。切换时清除旧视图并丢弃迟到响应，不广播租户选择。刷新重放保留原目标，不用新租户替换。登出时清空选择和缓存。
- 权限或范围被拒时停止相关操作，重新获取本人可见范围。403、404 不触发令牌刷新或跨租户重试。无 `report:export` 时不显示下载入口。

### 令牌存放

| 项 | 做法 |
|---|---|
| Access Token | 只放内存（Pinia store）。普通会话重载时有 CSRF Cookie 才尝试协调刷新。受限会话重载丢失内存后须重新登录 |
| Refresh Token | 由 HttpOnly Cookie 承载，前端**读不到、也不得尝试读取**；任何接口都不传 refresh 明文 |
| CSRF | 刷新及携带 refresh Cookie 退出时，将 `csrf_token` 写入 `X-CSRF-Token`。无 Cookie 的受限退出仅带 Bearer |

### 四层协调（缺一层就是没实现）

| 层 | 实现位置 | 要求 |
|---|---|---|
| L1 同标签单飞 | `src/auth/refresh.ts` | 模块级 `refreshPromise`，仅普通 access 过期的请求 共用；成功后 `generation++` |
| L2 跨标签互斥 | `src/auth/coordinator.ts` | `navigator.locks.request('secdata-hub:auth:refresh', {mode:'exclusive'}, fn)` |
| L3 结果广播 | `src/auth/channel.ts` | `BroadcastChannel('secdata-hub:auth')`，广播 `{type:'refreshed', generation, accessToken, expiresAt}` 与 `{type:'logout', reason}` |
| L4 降级 | 同 L2 文件 | 无 Web Locks → 意向广播 + `localStorage` 时间戳 + 40–120ms 抖动；两者均无 → 仅 L1 + 0–300ms 抖动，并 `console.warn` + 上报 |

**拿锁后必须先复核 `generation`**：若已被其它标签刷新过，直接采用广播来的 access token，**不要再发请求**——否则会变成"串行地各自轮转一遍"。

### 失败处理

| 情况 | 动作 |
|---|---|
| `AUTH_TOKEN_EXPIRED` | 普通会话协调刷新并重放原请求最多一次，再遇 401 则退出。受限会话直接重新登录 |
| `AUTH_TOKEN_REVOKED` | 清空失效会话，返回登录页，不刷新 |
| `AUTH_INVALID_CREDENTIALS` | 提示登录失败或旧密码错误，清空密码输入，不触发刷新 |
| `PASSWORD_CHANGE_REQUIRED` | 只显示改密流程，禁止自动重试业务请求 |
| `REFRESH_TOKEN_INVALID` / `EXPIRED` / `REVOKED` | 清空会话 → 跳登录页，**不重试** |
| `REFRESH_TOKEN_REUSED` | 同上 + 提示"会话异常，请重新登录"；**禁止任何自动重试** |
| `CSRF_TOKEN_INVALID` | 不重试，提示并刷新页面（多半是 Origin/Cookie 配置问题） |
| 刷新时网络失败 | 清理 `refreshPromise`、释放锁，**不缓存失败**；UI 不能卡在 loading |

刷新链整体清理后查无记录沿用 `REFRESH_TOKEN_INVALID`。记录保留时间不延长登录态。

### 账户与成员变更（[ADR-005](../docs/adr/ADR-005-account-lifecycle-and-audit.md)，待实现）

- 登录返回 `mustChangePassword=true` 时仅显示本人最小信息、改密和退出。受限令牌不续期，不广播为普通令牌。后端独立校验每个请求。
- 改密成功后清除旧令牌、租户选择与缓存，广播退出并提示用新密码登录。各标签丢弃旧会话发出的请求结果及迟到的刷新广播，禁止恢复已清空的权限。前端 `generation` 只协调刷新，服务端 `auth_version` 决定旧令牌能否使用。
- 平台解锁操作只向有 `user:write` 的其他平台管理员展示，提交安全原因。解锁后不自动登录。成员移除后刷新列表与权限，重加须显式选择角色并使用服务端返回的新成员 ID。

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

- 配置列表用页码，四类事件列表按下文游标翻页。
- 模板编辑支持"未保存即测"（`overrideConfig`）。
- 危险操作（停用租户、删目标、手动重试、发布模板）二次确认。
- 时间按用户时区展示，接口传 UTC。
- 表单错误提示对应后端错误码，不自己编文案逻辑。

## Vue 事件列表翻页

[DEC-026](../docs/API_SPEC.md#事件游标契约) 待实现。原始日志、标准事件、隔离与投递列表共用同一套交互。界面展示当前时间窗口、上一页、下一页和刷新。配置列表仍可跳页。

1. 首页省略 `before`，把响应 `page.from`、`page.to` 的 UTC 原字符串和完整筛选保存在当前视图内。时间格式化只供显示，避免通过 JS Date 往返丢失微秒。游标原样传回，禁止从最后一行时间自行拼装。
2. 下一页用 `page.nextBefore`，成功后才把本页请求的 `before` 压入内存历史，首页用空标记。上一页按历史栈顶重新请求，成功后再弹出。只存请求边界，回看时重新读取，不恢复旧预览。投递尝试翻页另存 `beforeAttemptNo`，不改变外层历史。
3. 历史为空禁用上一页，`hasMore=false` 禁用下一页。续页为空时仍可返回。请求期间禁用重复点击，用请求序号丢弃迟到响应。临时故障保留位置，重试同一边界。
4. 换筛选、页大小、租户、账号或主动刷新时，清空历史和旧结果，重新从首页查询。保持用户指定的绝对时间，相对时间刷新时重算。游标失效提示重新查询并回首页一次。授权失败清除受限内容，遵守既有会话处理规则，禁止自动切换范围。


## 设备接入（P2，待实现）

按 [DEC-024](../docs/API_SPEC.md#41-接入端点管理) 在登记表单按协议选择自动分配或指定平台接收端口。切换协议时移除不适用字段。Webhook 凭证只在接入配置页提交。409 提示重新选择或联系部署人员，不显示占用者。分别展示设备状态、端点配置和总开关，未验证连通性时不能显示“已连接”。

按 [DEC-025](../docs/API_SPEC.md#批量参数) 仅为含 Syslog 的设备显示批量条数（1 至 100）。说明默认满 100 条或首条等待 100 毫秒时安排写入。保留原设置时省略字段，恢复默认时显式传 null。仅有 HTTP 时不发送此字段，不把排队数量展示为已保存数量。


## 隔离区（P5，待实现）

按[查询契约](../docs/API_SPEC.md#隔离区查询)展示失败阶段、错误码、模板版本和处置时间。状态筛选仅有全部、待核准处置（`open`）、已放弃恢复（`ignored`）。切换条件重新取首页，收到到期响应时立即清空旧预览。两种状态都不显示重跑、转发、忽略或恢复操作。看板统计包括已处置记录。

## 模板发布（P4，待实现）

- 编辑器明确区分临时试解析和已保存草稿。未保存修改先另存版本，发布前二次确认目标与当前发布版。按[发布契约](../docs/API_SPEC.md#模板发布契约)提交确认时的草稿 `expectedVersionId` 和当前版 `expectedPublishedVersion`，仅后者首次传 null。禁止把试解析通过当成已发布。
- 同一请求未结束时禁止重复点击。422 后保留失败版本供查看，修改后另存草稿。状态冲突、请求超时或响应丢失时重新读取目标及当前版本，禁止自动重发。切换租户或模板时清理旧状态并丢弃迟到响应。成功后更新版本列表，不改变设备绑定。

## 设备模板绑定（P4，待实现）

- 按[接口契约](../docs/API_SPEC.md#绑定与回滚契约)从首页读取当前 ID。显示模板、版本和生效区间，回滚选项用历史绑定 ID 作键。切换租户或设备时清空选择并丢弃迟到响应。
- 提交时带 `expectedBindingId`，首次显式为 null。提交中禁用重复操作。冲突时刷新并让用户重新选择。响应丢失先查历史，禁止静默重提。发布成功不改变设备当前版本。

## 多目标投递与重试

[DEC-022](../docs/API_SPEC.md#手动重试契约) 待实现。按 `deliveryId` 标识列表行。事件汇总取服务端的状态和计数，重试中仍要显示死信数量。未路由、无需投递、结果未知和成功分别显示。没有分母显示“数据不足”，1/3 显示 33.33%。

点击重试前展示目标标识和版本变化，二次确认后提交当前记录及目标版本。202 显示“已安排重试”并重新查询。409 或网络结果不明时先查最新记录，不自动换版本重发。切换租户或列表刷新后丢弃旧响应。权限由后端复核，页面禁用按钮仅防止误点。

**Syslog 目标。** 按[DEC-023 配置约定](../docs/API_SPEC.md#syslog-目标配置)固定 JSON，只显示主机、端口、超时、报文上限和通用重试参数。切换到 Syslog 时丢弃 HTTP 头、URL 与凭证，提交前按当前协议检查上限。配置页提示明文传输限制，投递页显示“本地已发送”，UDP 测试不显示“对端已确认”。超长或编码错误提示核对配置与标准事件，不建议连续点击重试。

## 敏感数据展示（[ADR-004](../docs/adr/ADR-004-sensitive-data-boundary.md)，待实现）

- 初始密码、重置密码、Webhook 凭证与下游密钥不持久化、不广播、不写调试输出。提交完成或离开时清除输入。认证令牌仍遵守上面的会话协调约定。
- 试解析只在当前编辑区保留输入。`inputSource: "client"` 表示本次输入，样例变更后忽略旧响应，退出或切换账号、租户时清空。结果和错误用文本展示。
- 日志与隔离详情只显示服务端的 `preview`。`null` 表示内容已隐藏，`truncated=true` 标明摘要超长，不尝试拼接或补拉全文。测试仅用合成样本，失败证据按 TEST_PLAN §2 隔离。
- [DEC-021](../docs/API_SPEC.md) 到期后详情仍可能为 200。新响应的空预览须替换旧值，不从本地缓存、标准事件或上次请求拼回。404 时移除已失效的详情，不推断删除原因。

## 待实现清单

见 [DEVELOPMENT_PLAN](../docs/DEVELOPMENT_PLAN.md) P0-07 与各阶段的前端任务。

## 变更记录

- 2026-12-16 · V1.13 · DEC-029 明确隔离筛选和只读展示。
- 2026-12-16 · V1.12 · DEC-028 明确发布前确认和异常重查。
- 2026-12-16 · V1.11 · DEC-027 说明绑定选择和冲突处理。
- 2026-12-15 · V1.10 · DEC-026 明确翻页、重查和失效处理。
- 2026-12-15 · V1.9 · DEC-025 补充批量表单与默认值。
- 2026-12-14 · V1.8 · DEC-024 区分端点配置与实际连通状态。
- 2026-12-14 · V1.7 · DEC-023 同步 Syslog 表单和本地发送状态。
- 2026-12-14 · V1.6 · DEC-022 补充多目标计数与重试冲突展示。
- 2026-12-14 · V1.5 · DEC-021 补充空预览、详情失效和会话边界。
- 2026-12-14 · V1.4 · P0.6-07 补充 Vite 端口、代理对照与恢复的验收步骤。
- 2026-12-13 · V1.3 · P0.6-05 区分受限登录、失效与过期，补充跨标签清理要求。
- 2026-12-13 · V1.2 · P0.6-03 明确四段展示与凭证清理。
