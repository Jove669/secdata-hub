# deploy —— 部署与运维配置

> 状态：**未实现**（P0 建 compose，P7 加监控，P8 补部署文档）
> 上级：[README](../README.md)　｜　拓扑：[ARCHITECTURE §10](../docs/ARCHITECTURE.md)

## 职责

私有化部署所需的全部编排与配置：服务编排、网络暴露、卷、健康检查、指标抓取、看板。

## 目录

```
docker-compose.yml      postgres / redis / backend / collector / processor / dispatcher / nginx / prometheus / grafana
prometheus/             prometheus.yml（抓取配置）
grafana/                dashboards/*.json（看板即代码，纳入版本管理）
```

## 端口暴露原则

| 服务 | 是否对客户网络开放 |
|---|---|
| nginx（前端 + `/api/v1` 反代） | 是 |
| collector（Syslog UDP/TCP、HTTP ingest） | 是 |
| grafana | 按需（默认仅内网） |
| backend / processor / dispatcher / postgres / redis / prometheus | **否**，仅 compose 内部网络 |

## 关键约束

- 每个服务必须有 `healthcheck`，依赖服务用 `depends_on: {condition: service_healthy}`，避免启动竞态。
- 数据卷：`pgdata`、`redisdata`、`grafana-data`、`logs`；容器销毁不丢数据。
- Redis 必须开 AOF（`appendonly yes`），恢复行为需实测（`DR-10`），不得只靠假设。
- 容器不以 root 运行，不挂 `docker.sock`，不给特权模式。
- 所有密钥来自 `.env`，不进仓库；`.env.example` 必须完整且带注释。
- **端口表必须与 `README.md` 和 `ARCHITECTURE.md §10` 三处一致**，改动时同时改。

## 认证相关配置（`DEC-007`）

必须通过环境变量控制，不允许硬编码：

| 变量 | 生产 | 本地开发 |
|---|---|---|
| `COOKIE_SECURE` | `true`（HTTPS） | `false`（HTTP） |
| `COOKIE_SAMESITE` | `lax` | `lax` |
| `COOKIE_DOMAIN` | 留空（同域） | 留空 |
| `ALLOWED_ORIGINS` | 实际访问域名（CSRF 的 Origin 校验白名单） | `http://localhost:5173` |

生产前置 Nginx 必须：终止 TLS、同域反代 `/api/v1`（让 Cookie 是同站 Cookie）、不透传客户端 `Origin` 的伪造值以外的任何改写。**本地 HTTP 配置不得直接用于生产**——`Secure=false` 上线等于把 refresh token 放在明文信道里。

**HTTPS 是功能前提，不只是安全建议**（`DEC-010` / [ADR-001](../docs/adr/ADR-001-refresh-single-flight.md)）：Web Locks API 与 BroadcastChannel 都要求 secure context。若以 `http://内网IP` 对外提供服务，`navigator.locks` 不存在，前端跨标签刷新协调会落到降级路径，多标签同时刷新时存在**强制重新登录**的残留风险。交付时必须明确告知部署方这一后果，并由其决定是否启用 TLS。

## 部署产物（P8 补齐）

- 部署与升级说明（含端口、账号、权限、初始化步骤）
- 备份与恢复操作手册（必须实际演练一次 restore）
- 常见故障排查（依赖不可用、端口占用、卷权限）
