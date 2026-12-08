# 004 Refresh Token 轮转与撤销

> 状态：设计意图（未实现）
> 关联代码：计划路径 `backend/app/core/security/tokens.py`、`backend/app/modules/auth/service.py`、`frontend/src/auth/*`
> 关联文档：[ARCHITECTURE.md](../ARCHITECTURE.md) §9.1 §9.2 §9.5、[DATA_MODEL.md](../DATA_MODEL.md) §3.4、[API_SPEC.md](../API_SPEC.md) §1.7 §2、决策 `DEC-006` `DEC-007` `DEC-010`、[ADR-001](../adr/ADR-001-refresh-single-flight.md)
> 最后更新：2026-12-08

## 1. 这个技术解决什么问题

JWT 的固有矛盾：**无状态便于校验，但无法撤销**。access token 一旦签发，在过期前服务端没有"作废"的手段（除非每次请求都查库或查缓存，那就退回有状态了）。

轮转 + 家族机制是把两个矛盾拆开解决：

- 把"可撤销"的责任交给 refresh token（有状态，存库，7 天）。
- 把"无状态快速校验"留给 access token（15 分钟），用**短窗口**把不可撤销的风险压到可接受范围。

"重放检测"解决的是凭证泄漏的发现问题：正常客户端每次刷新都会用掉旧的；如果旧 token 又被用一次，说明有两方持有同一凭证——大概率是被复制了。

## 2. 为什么本项目需要它

1. 私有化部署给 MSSP，管理员会离职、设备会共用、密码会泄漏。必须有"改密后所有会话立即失效"的能力，这不是锦上添花。
2. 客户是安全服务商，对"登出即刻失效"有天然预期。做不到必须**明说**，而不是含糊过去。
3. 不引入 Redis 依赖（`DEC-006`）：P0 只起 PG + Redis（后者给数据面），认证链路完全不需要 Redis。

## 3. 替代方案与放弃原因

| 方案 | 问题 |
|---|---|
| 纯 access token，无 refresh | 只能靠长有效期维持体验，风险窗口从 15 分钟变成几小时/几天 |
| access + refresh，refresh 不轮转（长期固定） | 一旦泄漏，攻击者可长期续命；且无法发现泄漏 |
| 每次请求查库校验 token 状态 | 变成有状态校验，等于放弃 JWT 的收益，且每个请求一次 DB 查询 |
| Redis 黑名单（存已吊销的 jti，带 TTL） | **本身是可行方案**，但多一个运行时依赖，且 Redis 挂则登出失效；15 分钟窗口下收益有限（`DEC-006` 已否决） |
| Refresh 用 JWT 而非随机串 | 无法在不查库的情况下判断轮转状态；随机串 + 哈希查找更直接 |

## 4. 当前实现的关键位置（计划）

```
backend/app/core/security/tokens.py   create_access(user) / issue_refresh(user, family) / hash_token(raw)
backend/app/modules/auth/service.py   login / refresh（轮转+重放检测）/ logout / revoke_all(user, reason)
backend/app/core/deps.py              get_current_user（只校验 access）/ require_tenant / require_permission
backend/app/api/v1/auth.py            4+2 个端点，负责 Cookie 读写与 CSRF 校验
```

关键点：

- **生成**：`secrets.token_urlsafe(32)`，≥256 bit 熵；不用 JWT（不需要自解释，只需要能查库）。
- **存储**：`sha256(token)` 的 hex，`char(64)`。token 本身高熵，不需要 bcrypt/argon2（慢哈希是防低熵口令爆破，不是防高熵随机串）。
- **轮转在一个事务里**：`UPDATE 旧行 SET revoked_at=now(), revoked_reason='rotated', replaced_by_id=新id` + `INSERT 新行（同 family_id, parent_id=旧id）`。两步必须同事务，否则中间崩溃会出现"旧已废新未生"的锁定。
- **重放检测**：查到记录但 `revoked_reason='rotated'` → `UPDATE ... SET revoked_reason='reuse_detected' WHERE family_id=? AND revoked_at IS NULL` → 401 + 审计。注意这里要**整族**吊销，只吊销当前条没有意义。
- **Cookie 写入**：属性集中在配置里（`COOKIE_SECURE` / `COOKIE_DOMAIN` / `COOKIE_SAMESITE`），代码里不出现硬编码常量，避免开发配置泄漏到生产。
- **CSRF 校验放在依赖里**：`require_csrf` 依赖只挂在 refresh/logout 上，而不是全局中间件——全局会把 Bearer 接口也拖下水。

## 5. 失败场景

| 场景 | 现象 | 应对 |
|---|---|---|
| 前端并发刷新（多标签页同时 401） | 两次 refresh 用同一个 token，第二次被判"重放"→ 全家被吊销，用户被踢出 | **已定（`DEC-010` / [ADR-001](../adr/ADR-001-refresh-single-flight.md)）**：服务端严格轮转**不加宽限**；前端四层协调——同标签单飞 → Web Locks 跨标签互斥 → BroadcastChannel 结果广播 → 无 Web Locks 时软锁降级 |
| 刷新后响应丢失（网络问题） | 客户端没拿到新 token，旧 token 已废 → 用户被登出 | 属可接受失败（要求重新登录），但要在前端提示"会话已过期"而不是报错 |
| 用户多设备登录 | 各自独立 `family_id`，互不影响 | 设计上允许；`logout-all` 才全撤 |
| Cookie 被浏览器拦截（SameSite/Secure 配错） | 刷新永远 401，表现为"登录后马上掉线" | 配置项集中 + 启动时打印实际 Cookie 配置；测试 `TC-AUTH-012` |
| 跨站部署（前后端不同域） | `SameSite=Lax` 下 Cookie 不发送 | 需要重评 `SameSite=None` + `Secure` + 更严格 CSRF，属配置变更，需记决策 |
| 系统时钟偏差 | `expires_at` 判断错误 | 值比较在 DB 内用 `now()`，不依赖应用服务器时钟 |
| token 表无限增长 | 磁盘与索引膨胀 | 计划任务清理"过期超 7 天"的记录（`DATA_MODEL.md` §12） |

## 6. 如何测试

- `TC-AUTH-006` 轮转：断言旧记录 `revoked_reason='rotated'`、新记录 `family_id` 相同、`parent_id` 指旧 id。
- `TC-AUTH-007` 重放：手工拿已轮转 token 再刷一次，断言整族被撤销 + 审计写入。
- `TC-AUTH-010/011` 全量撤销：改密/禁用后旧会话失效。
- `TC-AUTH-012` Cookie 属性：直接读响应头断言，不靠"人工点一下看看"。
- `TC-AUTH-013~015` CSRF：缺头、错配、恶意 Origin 三种都要单独断言。
- `TC-AUTH-009` 固化已知限制：断言登出后 access 在窗口内仍可用——**这条用例的作用是防止有人"悄悄改成查库"**，也防止文档撒谎。

## 7. 当前限制（必须写进运维/交付文档）

- 登出、改密、禁用后，**已签发的 access token 在剩余有效期（≤15 分钟）内仍可用**。所有"立即失效"的说法必须改成"至多 15 分钟内失效"。
- 重放检测会惩罚并发刷新；**这不能靠加宽限窗口解决**（那等于削弱唯一能发现凭证泄漏的手段），只能靠客户端排队。当前方案是"同标签单飞 + Web Locks 跨标签互斥 + BroadcastChannel 广播"，无 Web Locks 时降级为软锁，仍有"同时刷新 → 强制重登"的残留概率（`DEC-010`）。
- Web Locks 与 BroadcastChannel 都需要 **secure context**，非 HTTPS 私有化部署会长期处于降级模式。
- 不同浏览器访问同一账号是两条独立会话链，彼此没有任何协调通道——这是协议层面的固有限制，不是实现缺陷。
- `family_id` 只能发现"同一 token 被用两次"，不能发现"攻击者先轮转、把合法用户踢下线"的情况——后者表现为合法用户刷新失败，需要运维视角的异常会话监控（未来增强）。
- 没有设备指纹/会话列表 UI（V1 不做），用户看不到"我在哪些设备登录"。

## 8. 规模扩大后怎么演进

1. 需要"会话列表 / 踢设备"→ `refresh_tokens` 已有 `user_agent` `ip_address`，加一个列表页即可。
2. 需要即时撤销 access → 引入 Redis 黑名单（存 `jti` + TTL=剩余有效期），代价是多一个依赖，需重新记决策。
3. 多租户 SSO / OIDC → 认证层抽象出 provider 接口，token 逻辑保持独立。
4. 多标签协调不够可靠时 → 用 Service Worker 做单点认证代理（`ADR-001` 已列为"暂缓"，需另立 ADR 重评成本）。**不用宽限窗口**——那条路已被否决。
