# deploy —— 部署与运维配置

> 文档版本：V1.5
> 文档状态：部分实现
> 最后更新：2026-12-14
> 上级索引：[README](../README.md)　｜　拓扑：[ARCHITECTURE §10](../docs/ARCHITECTURE.md)

当前 Compose 定义 PostgreSQL、Redis 和 backend，起栈与在线迁移尚未验证。其余服务见 [目标拓扑](../docs/ARCHITECTURE.md#10-部署拓扑)。

## V1 目标职责

私有化部署所需的全部编排与配置：服务编排、网络暴露、卷、健康检查、指标抓取、看板。

## 当前目录

```
docker-compose.yml      postgres / redis / backend
Dockerfile.backend      backend 镜像构建
prometheus/             占位，P7 补抓取配置
grafana/                占位，P7 补仪表盘
```

## 目标部署的端口暴露原则

当前开发配置把 PG、Redis 映射到宿主机回环地址，backend 使用 `8000:8000`，未限定回环地址。下表为目标部署要求，尚待全栈验证。

| 服务 | 是否对客户网络开放 |
|---|---|
| nginx（前端 + `/api/v1` 反代） | 是 |
| collector（Syslog UDP/TCP、HTTP ingest） | 是 |
| grafana | 按需（默认仅内网） |
| backend / processor / dispatcher / postgres / redis / prometheus | **否**，仅 compose 内部网络 |

## 关键约束

- 当前 backend 通过 `depends_on: condition: service_healthy` 等待两项依赖，容器自身用 `/healthz` 判断存活。启动验收另查 `/readyz`。后续服务也须有健康检查，按依赖关系等待健康。
- 当前 [Compose](docker-compose.yml) 中的卷键为 `postgres-data`、`redis-data`。实际卷名应按当前项目标签和挂载确认。勿把目标拓扑或示例卷名当作清理对象。保留卷不能替代备份和恢复验证。
- Redis 必须开 AOF（`appendonly yes`），恢复行为需实测（`DR-10`），不得只靠假设。
- 容器不以 root 运行，不挂 `docker.sock`，不给特权模式。
- 所有密钥来自 `.env`，不进仓库；`.env.example` 必须完整且带注释。
- **端口表必须与 `README.md` 和 `ARCHITECTURE.md §10` 三处一致**，改动时同时改。

## 开发环境故障恢复

按 [ADR-008](../docs/adr/ADR-008-development-startup.md) 处理。下列操作只适用于授权的独立开发环境，当前脚本尚未实现这些保护。

| 现象 | 先核对 | 恢复与复验 |
|---|---|---|
| 配置校验失败 | 从仓库根目录使用 `docker compose --env-file .env -f deploy/docker-compose.yml config --quiet`，确认必填项与宿主环境覆盖 | 修正缺值、占位符或冲突，再校验。命令成功不代表凭证正确，禁止分享展开的配置 |
| 数据库健康但应用连接失败 | PG 初始化身份、库名、宿主机 URL、容器内服务名和实际卷。容器内使用 `postgres:5432` 与 `redis:6379` | 已有卷不会因修改初始化变量自动改密。优先恢复匹配的有效配置，确需改密按授权数据库流程处理并同步连接设置，再复查 `/readyz` |
| 端口或容器名冲突 | 项目名 `secdata-hub`、固定容器名 `secdata-postgres`、`secdata-redis`、`secdata-backend`，工作区标签和挂载卷 | 查明归属后选择独立环境。仅修改 Compose 项目名不能解除固定名称或宿主机端口冲突 |
| 部分启动、超时或中断 | 核对每个目标的运行与健康状态，确认后台是否仍在拉取或创建 | 保留容器、网络与卷。故障排除后按同一模式重试，复查原数据和另一工作区不受影响 |

[示例配置](../.env.example) 中关于修改初始化参数后删除卷的注释待修正。**不要把删除卷当作密码轮换或启动修复步骤。** 确需重建的场景须独立确认数据可丢弃或备份可恢复，并获得明确授权。

## P0 验收资源隔离与回收

按 [TC-ENV-001、006](../docs/TEST_PLAN.md#环境与代理用例) 在一次性环境记录原有资源、本次新增资源和可回收范围。先核对 Docker 上下文、服务标签、网络、端口及实际卷挂载。配置中的固定名称和端口不会随工作区自动隔离。

- 当前 backend 容器覆盖宿主机连接配置，Redis 指向服务 `redis` 的 DB 0。宿主机选择其他 DB 不能隔离容器。优先使用独立临时 Redis，探活不清库。
- 分别核对 PostgreSQL 初始化身份、应用身份及迁移身份。当前编排将 `POSTGRES_USER` 同时用于初始化和 backend 连接。须核实实际权限，超出测试用途时阻塞相应验收，不能直接复用初始化身份作为应用测试角色。
- 启动失败时保留现场供复查。测试结束或中断后，先记录脱敏结果并关闭本次客户端，再核对创建记录、归属和授权范围。只回收本次授权的资源，检查对照卷与原有数据。禁止直接对整个项目删卷。无法核实的资源隔离登记，由测试环境负责人复核。

## backend 镜像构建边界

- [Compose](docker-compose.yml) 将仓库根目录作为构建上下文。现有 [deploy/.dockerignore](.dockerignore) 位于子目录，不能据此认定根目录的 `.env` 和 Git 数据已被排除。当前只在无真实凭证、无个人数据的隔离副本评估构建。
- 06-C 实现时将有效忽略规则放到仓库根目录，排除实际环境文件、Git 数据、虚拟环境、依赖目录、测试缓存和日志。保留构建所需的 Python 源码、`pyproject.toml`、`README.md` 与 `LICENSE`。检查是否有优先级更高的 Dockerfile 专用忽略文件。
- 当前 [Dockerfile](Dockerfile.backend) 在安装项目前未复制打包元数据引用的 README 和许可证。后续补齐并执行干净构建。用合成标记分别检查送入构建器的文件集和镜像层，不能从成品镜像没有该文件推断上下文安全。构建与暴露风险均待 [TC-DEV](../docs/TEST_PLAN.md#开发启动验收) 实测。

## 认证相关配置（`DEC-007`）

必须通过环境变量控制，不允许硬编码：

| 变量 | 生产 | 本地开发 |
|---|---|---|
| `COOKIE_SECURE` | `true`（HTTPS） | `false`（HTTP） |
| `COOKIE_SAMESITE` | `lax` | `lax` |
| `COOKIE_DOMAIN` | 留空（同域） | 留空 |
| `ALLOWED_ORIGINS` | 实际访问域名（CSRF 的 Origin 校验白名单） | `http://localhost:5173` |

生产前置 Nginx 必须：终止 TLS、同域反代 `/api/v1`（让 Cookie 是同站 Cookie）、不透传客户端 `Origin` 的伪造值以外的任何改写。**本地 HTTP 配置不得直接用于生产**——`Secure=false` 上线等于把 refresh token 放在明文信道里。

**生产必须启用 HTTPS**（[ADR-004](../docs/adr/ADR-004-sensitive-data-boundary.md)）。覆盖管理面、Webhook 入口和携带凭证的 HTTP 下游。禁止外部绕过 TLS 终止层直连明文端口。仅受控本地开发与演练可用 HTTP 和合成数据。非安全上下文可能缺少 Web Locks，多标签刷新有强制重登风险，详见 [ADR-001](../docs/adr/ADR-001-refresh-single-flight.md)。

**部署验收（待 P8 验证）**

- [ADR-007](../docs/adr/ADR-007-safe-logging-and-errors.md) 要求分别检查代理和应用的访问日志、错误日志及指标。只使用固定路由模板、状态码等安全字段，未匹配使用 `unmatched`。请求 ID 须先核验，指标禁止使用请求、追踪和业务对象 ID 标签。
- 用合成请求核对成功、未知路径、超限与异常分支，检查代理和应用输出均不含敏感标记。备份含未改写的业务日志，须限制访问，不作为诊断附件。
- 代理先行拒绝时没有应用上下文。禁止记录实际路径、请求行、查询串、请求体、认证头、Cookie 与凭证摘要。默认访问和错误输出若不能保证安全，须关闭原文通道并保留固定安全事件。核对启动失败及容器标准输出与错误输出，不能只查看应用 JSON。P3、P8 用真实代理联合验证 TC-SEC-008 和 TC-LOG-014。当前尚未完成部署验证。

## 接入端口核对

[DEC-024](../docs/ARCHITECTURE.md#414-入站端点归属) 是 P3、P8 的设计要求。当前 Compose 未配置 Collector。1514、1515 与内部 8081 仅为示例。

1. 按协议核对部署许可集合、宿主机端口、容器实际接收端口和登记端点。Syslog 同号一一映射，排除其他服务已占用的端口。端口未就绪时报告故障，不转投其他设备。
2. 共享出口前按设备限制可达目标，或通过可信转发隔离。仅在出口之后按同一个 IP 放行无法防止设备互投。不能隔离时使用独立凭证的 HTTPS Webhook。
3. 禁止绕过 HTTPS 代理直连生产内部入口。代理清除外部转发头，只写入经核验的单一来源。用[端点归属用例](../docs/TEST_PLAN.md#端点归属验收)验证正常路径、拒收和误投阻断。


## 部署产物（P8 补齐）

- 部署与升级说明（含端口、账号、权限、初始化步骤）
- 备份与恢复操作手册（必须实际演练一次 restore）
- 常见故障排查（依赖不可用、端口占用、卷权限）

## 变更记录

- 2026-12-14 · V1.5 · DEC-024 登记端口映射、可信来源与隔离核验要求。
- 2026-12-14 · V1.4 · P0.6-07 补充宿主机与容器连接核验、故障留证及受控回收要求。
- 2026-12-14 · V1.3 · P0.6-06-C 校正开发卷名，补充启动恢复、已有卷改密与构建上下文保护。
- 2026-12-14 · V1.2 · P0.6-06-B 区分代理与应用输出，补充采集及拒绝分支验收。
- 2026-12-13 · V1.1 · P0.6-03 明确生产 HTTPS 与代理日志验收。
