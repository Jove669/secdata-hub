# ADR-001 前端会话协调：同标签单飞 + 跨标签互斥，服务端严格轮转

> 文档版本：V1.3
> 文档状态：设计草案（未实现）
> 最后更新：2026-12-14
> 上级索引：[INDEX.md](../INDEX.md)
> 决策状态：**已接受（Accepted）**
> 决策编号：`DEC-010`（登记于 [ARCHITECTURE.md](../ARCHITECTURE.md) §11.2）
> 决策日期：2026-12-08
> 影响阶段：P1（认证实现）、P8（部署与验收）
> 关联：`DEC-006`（令牌轮转）、`DEC-007`（Cookie + CSRF）、[TEST_PLAN.md](../TEST_PLAN.md) `TC-AUTH-023~032`、[frontend/README.md](../../frontend/README.md)

---

## 1. 背景

`DEC-006` 规定 Refresh Token 每次使用后立即轮转，旧 token 置 `rotated`；若已 `rotated` 的 token 再次出现，视为凭证泄漏，**吊销整个 `family_id`**。

这条规则本身是对的，但它与浏览器的现实冲突：**Refresh Cookie 是整个浏览器共享的**，而管理界面常被同时开在多个标签页里。当 access token 在同一时刻过期，多个标签页会几乎同时带着**同一个** refresh 值去刷新——第一个成功轮转，第二个命中的就是 `rotated`，于是整个家族被吊销，用户被踢出登录。

这不是安全漏洞，而是一个**协调问题**：服务端行为正确，客户端发起方没有排队。

## 2. 问题拆解（并发的三个来源）

| 来源 | 描述 | 后果 |
|---|---|---|
| 同标签多请求 | 一个页面并发发出 N 个 API 请求，全部 401，各自触发刷新 | N 次刷新，第 2 次起被判重放 |
| 跨标签同时刻 | 多标签的 access token 同时过期（同一登录时刻签发，过期也几乎同时） | 同上，且更难预测 |
| 标签恢复 | 后台标签被唤醒 / `visibilitychange` 时补刷 | 与前台刷新撞车 |

**关键事实**：Cookie 是浏览器级共享的，所以"每个标签各自持有一份 refresh token"这一前提不成立。任何"各标签管好自己"的方案都无法解决问题。

## 3. 决策

### 3.1 服务端：不做任何容忍（严格轮转）

- 旧 Refresh Token 在轮转成功后**立即失效**，无任何宽限窗口。
- 已 `rotated` 的 token 被再次使用 → **立即吊销该 `family_id` 下全部 token**，返回 `401 REFRESH_TOKEN_REUSED`，写 `audit_logs(auth.refresh_replay)`。
- **不引入 3–5 秒宽限窗口**。理由见 §7.1。
- `REFRESH_TOKEN_REUSED` 是**终态**：客户端不得自动重试、不得吞掉错误，必须登出并提示重新登录。

### 3.2 前端：分层协调（四层，按可用性逐级降级）

| 层 | 机制 | 作用域 | 作用 |
|---|---|---|---|
| L1 | 模块级 `refreshPromise`（single-flight）+ 世代号 `generation` | 当前标签页 | 同标签页普通 access 过期的请求 共用一次刷新 |
| L2 | Web Locks（`navigator.locks.request('secdata-hub:auth:refresh', {mode:'exclusive'})`） | 全浏览器同源 | 跨标签页互斥，保证同一时刻只有一个刷新在飞 |
| L3 | BroadcastChannel（`secdata-hub:auth`） | 全浏览器同源 | 广播刷新结果/登出事件，避免"第二个标签白刷一次" |
| L4 | 降级路径（§5） | 视能力而定 | L2 或 L3 不可用时的兜底 |

### 3.3 关键实现约束

1. **拿到锁后必须先复核，不能直接刷新。** 持锁期间可能已有别的标签刷新成功；若 `generation` 已前进，直接采用广播来的 access token，**不再发请求**。不做复核，L2 就退化成"串行地各自轮转一遍"，虽不会吊销家族，但会产生无意义的轮转与 `Set-Cookie` 抖动。
2. **广播的是 access token 与其过期时间**，不是 refresh token（后者前端本来就拿不到）。
3. **刷新失败要广播登出**，避免其它标签各自再撞一次 401。
4. 刷新成功后，原请求**重放一次**；重放仍 401 → 登出，不进入循环。
5. [ADR-005](ADR-005-account-lifecycle-and-audit.md) 限定下图及并发 401 场景为普通会话的 `AUTH_TOKEN_EXPIRED`。旧密码错误和受限会话不触发刷新。改密成功或收到 `AUTH_TOKEN_REVOKED` 后清空旧会话并广播退出，忽略旧会话的迟到响应与刷新广播。
5. 刷新进行中的网络失败**不得缓存为"永久失败"**：释放锁、清理 `refreshPromise`，下次操作可重试，避免 UI 卡在 loading。

```mermaid
sequenceDiagram
    participant TA as 标签页 A
    participant TB as 标签页 B
    participant LK as Web Locks
    participant CH as BroadcastChannel
    participant API as backend /auth

    TA->>TA: 3 个请求同时 401 → L1 单飞（1 个 Promise）
    TB->>TB: 2 个请求同时 401 → L1 单飞（1 个 Promise）

    TA->>LK: request('auth:refresh', exclusive)
    LK-->>TA: 获锁（gen=5）
    TB->>LK: request(...) → 排队等待

    TA->>API: POST /auth/refresh（Cookie + CSRF）
    API-->>TA: 新 access + Set-Cookie 新 refresh（旧已 rotated）
    TA->>CH: {type:'refreshed', gen:6, accessToken}
    TA->>LK: 释放
    TA->>TA: 重放 3 个请求

    LK-->>TB: 获锁
    TB->>TB: 复核 gen：已是 6（>5）→ 直接采用广播的 token
    Note over TB: 不发网络请求，避免二次轮转
    TB->>TB: 重放 2 个请求
```

## 4. 为什么广播 access token 而不是让其它标签"再刷一次"

| 方案 | 问题 |
|---|---|
| 其它标签拿到锁后用新 Cookie 再刷一次 | 每次多一次轮转 + `Set-Cookie`；N 个标签 = N 次轮转；每次轮转都写一行 `refresh_tokens`，且扩大了"某次响应丢失导致会话断"的窗口 |
| 其它标签调 `/auth/me` 重新取会话 | `/auth/me` 需要 access token，而它正是缺的东西——死循环 |
| 传"已刷新"信号但让标签用旧 access token 继续 | 旧 token 仍在有效期内（≤15 分钟）确实可用，但当它真的过期时又回到原点 |

广播 access token 的暴露面评估：`BroadcastChannel` 只在**同源**上下文之间通信；access token 本来就以明文存在于该源的内存中。因此它扩大的是"同源内另一个页面也能读到"，而在同源已被攻破（XSS）的前提下，token 本就可被读取。**不接受**的替代是把 token 写进 `localStorage`（跨标签天然共享，但持久化 + 被 XSS 长期读取，风险显著更大）。

## 5. 降级策略（必须实现，不是可选）

| 级别 | 可用条件 | 协调方式 | 残留风险 |
|---|---|---|---|
| **A** | `navigator.locks` 存在且 `BroadcastChannel` 存在 | L1 + L2 + L3 全开 | 无（同一时刻最多一次刷新） |
| **B** | 无 Web Locks，有 BroadcastChannel | L1 + **软锁（软互斥）**：刷新前广播 `intent`，等待 40–120ms 抖动收集 `in-progress` 应答；无应答者以 `localStorage` 时间戳做"意向占位"后执行；执行前复核世代号 | **存在竞态**：两个标签可能同时进入刷新 → 服务端吊销家族 → **用户被强制重新登录**。概率随同时过期标签数上升，非零 |
| **C** | 两者都不可用（老浏览器 / 非安全上下文 / 隐私模式限制） | 仅 L1 + 触发前 `0–300ms` 随机抖动 | 同上，概率更高；UI 必须在登出时给出"会话异常"解释，而不是静默跳转 |
| **D**（拒绝） | — | 放宽服务端 / 把认证搬到 Service Worker 做单点 | 前者削弱检测（§3.1 明确否决）；后者 V1 过度设计，若将来要做须另立 ADR |

**部署前提**　生产必须使用 HTTPS。Web Locks 依赖安全上下文，BroadcastChannel 需独立检测。非安全上下文可能触发 B/C 级降级，受控开发环境不得据此推断生产可用性。

## 6. 失败与边界

| 场景 | 行为 |
|---|---|
| 刷新成功但响应丢失（网络中断） | 服务端已轮转，浏览器已收到新 Cookie（若 `Set-Cookie` 丢了则 Cookie 仍是旧的 → 下次用旧值必触发 `REUSED`）。属不可恢复：提示重新登录。**不得**通过"重试旧 token"补救 |
| 刷新进行中用户关闭标签页 | 锁随上下文销毁释放；其它标签可正常刷新 |
| 一个标签登出 | 广播 `{type:'logout'}`，其它标签清空内存 token 并跳登录页，且**不再自行刷新** |
| 同一浏览器切换账号 | 不可能共存：Cookie 单值。切换即覆盖，旧标签的 access token 会在 ≤15 分钟内失效 |
| 浏览器休眠唤醒后集体过期 | 走 L1/L2：只有一个标签真正刷新，其余复用 |
| 服务端返回 `REFRESH_TOKEN_REVOKED` / `EXPIRED` | 与 `REUSED` 同样处理：登出 + 广播。**不重试** |
| 时钟偏差 | 过期判断以 `expiresAt`（服务端给的 `expiresIn` 推算）+ 提前量，且不信任本地时钟做安全判断 |

## 7. 备选方案与否决理由

| 方案 | 结论 | 理由 |
|---|---|---|
| 7.1 服务端 3–5 秒宽限窗口 | **否决** | 宽限的本质是"允许多一次使用"，攻击者拿到旧 token 后获得同样的 3–5 秒窗口；且宽限让"重放=泄漏"这个判定从确定性退化为概率性。为工程便利削弱唯一能发现凭证泄漏的机制，不可接受 |
| 7.2 只做同标签 Promise 单飞就宣称支持多标签 | **否决** | 不成立。同标签单飞对跨标签并发毫无作用（§2 已说明 Cookie 是浏览器级共享） |
| 7.3 access token 存 `localStorage` 供跨标签共享 | **否决** | 持久化 + XSS 长期可读，风险高于收益 |
| 7.4 每个标签独立 refresh token（多 Cookie 名） | **否决** | 服务端要为同一用户维护多份 Cookie 名与路由逻辑，复杂度远超收益；且无法解决"同一 cookie 并发"这一根因 |
| 7.5 Service Worker 统一代理认证 | 暂缓 | 能力更强（真正单点），但引入 SW 生命周期、更新与调试成本，V1 不必要 |
| 7.6 把 `refresh_tokens.family_id` 做成"每标签一个家族" | **否决** | 需要客户端主动上报标签身份（可伪造），且服务端无法区分"两个标签"与"一个被盗凭证" |

## 8. 影响

**代码（P1 内新增，不扩大阶段范围）**

```
frontend/src/auth/session.ts     内存态：accessToken / expiresAt / generation
frontend/src/auth/refresh.ts     L1 单飞 + 锁获取 + 复核 + 重放
frontend/src/auth/coordinator.ts L2 Web Locks / L4 降级软锁
frontend/src/auth/channel.ts     L3 BroadcastChannel 消息编解码
frontend/src/auth/http.ts        fetch 封装：普通 access 过期 → 触发刷新 → 重放一次
```

**测试**：`TC-AUTH-023~032`（见 TEST_PLAN §3.1），含同标签并发、跨标签并发、跨标签复用、登出同步、降级路径、重放终态、刷新中断。
另按 `TC-AUTH-059~060` 验证改密、撤销和受限会话不会误触发刷新。

[DEC-021](../DATA_MODEL.md#清理顺序) 补充服务端历史边界。过早删除单行会令活跃家族漏掉重放。整族最晚到期满 7 天才可清理，仍存在的 `rotated` 记录先判重放。清理后查无记录返回 `REFRESH_TOKEN_INVALID`，与 `REFRESH_TOKEN_REUSED` 一样终止会话、不重试。无需新客户端锁。验收见 `TC-AUTH-061~063`。

**文档**：本 ADR、README 前端认证契约、`frontend/README.md`、`ARCHITECTURE.md` §9、`TEST_PLAN.md`、`DEVELOPMENT_PLAN.md` P1。

**部署**：生产必须 HTTPS（不再只是建议），否则跨标签协调降级且 `Secure` Cookie 不可用。

## 9. 验收标准（可测，与 `TC-AUTH` 一一对应）

1. 旧 Refresh Token 轮转后**立即**失效（无宽限，紧邻的第二次使用即失败）→ `TC-AUTH-006` `TC-AUTH-031`
2. 旧 token 再次使用 → 吊销对应 `family_id` 全部 token → `TC-AUTH-007`
3. 服务端代码中**不存在**任何宽限窗口参数/常量/配置项 → 代码审查项，`TC-AUTH-031` 附带检查
4. 同标签页并发 401 → 只产生 **1 次** `/auth/refresh` 网络请求 → `TC-AUTH-023`
5. 跨标签页并发（L2 可用）→ 只产生 **1 次** 刷新，另一标签复用广播结果、**不额外轮转** → `TC-AUTH-026` `TC-AUTH-027`
6. 降级路径（无 Web Locks）→ 有明确降级实现与运行时日志，不得静默退化为"各刷各的" → `TC-AUTH-029`
7. 两者都不可用 → 明确提示 + 可观测告警，且不宣称支持多标签 → `TC-AUTH-030`
8. refresh token 全程 HttpOnly，前端代码中**不存在**读取 refresh Cookie 的语句，也不向任何接口传递其明文 → 代码审查 + `TC-AUTH-012`
9. 登出/REUSED/REVOKED 在标签间一致生效，不出现"一个标签已登出、另一个还在刷" → `TC-AUTH-028` `TC-AUTH-032`

## 10. 仍未解决的风险（已知并接受）

1. **降级模式下的竞态是真实的**：无 Web Locks 时两标签仍可能同时刷新，导致强制重新登录。缓解手段（抖动 + 意向广播 + 世代复核）只能降低概率，不能消除。**不接受**为此放宽服务端。
2. **非 HTTPS 的降级风险**　受控本地开发与演练需说明多标签强制重登风险。生产必须启用 HTTPS，见 [ADR-004](ADR-004-sensitive-data-boundary.md)。
3. **`generation` 只在本浏览器同源内有效**：用户开两个不同浏览器访问同一账号，属于两条独立会话链，各自 refresh 会互相"看见"同一个 Cookie 的轮转结果 → 仍可能触发 `REUSED`。浏览器之间没有任何协调通道，**这是协议层面的固有限制**，需在运维文档中说明（建议同一账号单浏览器使用，或将来引入"按设备族隔离"的令牌策略，属 V2 议题）。
4. **广播 access token 扩大了同源内暴露面**：接受，理由见 §4。
5. **Service Worker 方案未评估到底**：若将来要求"真正单点认证代理"，需另立 ADR 并重新评估调试成本。

---

## 变更记录

| 日期 | 版本 | 变更 |
|---|---|---|
| 2026-12-14 | V1.3 | DEC-021 补充整族清理前后刷新失败的处理 |
| 2026-12-13 | V1.2 | P0.6-05 明确普通会话过期才触发 401 刷新，受限、撤销与改密分支见 ADR-005 |
| 2026-12-13 | V1.1 | P0.6-03 按 DEC-015 对齐生产 HTTPS 与受控演练说明，保留 DEC-010 的轮转、协调和验收要求 |
| 2026-12-08 | V1.0 | 首次建立：确认方案 A（前端单飞 + 服务端严格轮转，无宽限窗口），定义 L1–L4 四层协调、三级降级、5 项否决方案、10 条验收标准、5 项残留风险 |
