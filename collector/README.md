# collector —— 日志接入进程

> 文档版本：V1.7
> 文档状态：部分实现
> 最后更新：2026-12-24
> 上级索引：[README](../README.md)　｜　设计：[ARCHITECTURE §4.1](../docs/ARCHITECTURE.md)　｜　笔记：[001 asyncio 与 framing](../docs/learning-notes/001-asyncio-tcp-framing.md)

`python -m collector --once` 可验证入口和配置。当前不监听端口、不写库，日志接入计划在 P3 实现。

[独立进程验证](../docs/TEST_PLAN.md#独立进程启停验证)覆盖 JSON 和控制台。默认 INFO 下，带 `--once` 记录启动和退出，省略时记录启动和未实现警告，两者均退出 0。配置读取失败只报 `collector: startup_failed` 并退出 1，未知参数只报 `collector: invalid_arguments` 并退出 2。

## V1 目标职责

一个 asyncio 独立进程，负责把日志**收进来、落库、入队**：

1. 监听 Syslog UDP / Syslog TCP / HTTP Webhook。
2. 按 [DEC-024](../docs/ARCHITECTURE.md#414-入站端点归属) 用协议与实际接收端口或 HTTP 凭证摘要定位端点，核对来源、租户、设备、端点和接入开关。
3. TCP 按端点配置分帧，处理半包、粘包与超长。旧连接不能沿用建连时的授权。
4. 按[批量写入设计](../docs/ARCHITECTURE.md#原始日志批量写入)限制长度、速率、在途条数与原始字节数。
5. 按 [DEC-020](../docs/ARCHITECTURE.md#调度与业务领取) 在 T1 复核原归属、来源与当前配置，通过后共同写入[元数据与唯一正文](../docs/DATA_MODEL.md#原始正文与元数据)、允许处理时间和首次补偿时间。确认提交后才能按持久化结果返回 202。
6. 提交确认后以 `raw_event_id` 首次 XADD，成功时只更新观测时间。失败计数告警，保留补偿资格。补投与租约回收由 Processor 负责。

## 边界（越界即错）

- **不解析业务字段**，不做字段映射（那是 `processor/`）。
- **不发下游**（那是 `dispatcher/`）。
- **不直接改动配置**，只读设备/端点/接入配置。
- 未通过归属核验的输入只做安全计数。不保存正文，不进隔离区、不入队，禁止使用默认租户。

## 目录

```
syslog/      udp_listener.py / tcp_listener.py
http/        webhook.py（/ingest/{pathToken}）
common/      framing.py（NewlineFramer / OctetCountingFramer）、queue.py（有界队列）、
             source_resolver.py（来源识别）、raw_writer.py（按端点或 HTTP 请求写入）
tests/       unit + integration
```

## 关键约束

- 一次 `read()` ≠ 一条日志，逐连接独立缓冲。
- 所有队列必须有容量与满时行为；无界队列视为 bug。
- UDP 不承诺不丢；超长与丢弃必须计数并暴露指标。
- Redis 不可用时仍能落库。T1 结果未知时按原 ID 向主库核实，禁止提前确认或通知。P3 验证[故障矩阵](../docs/TEST_PLAN.md#原始日志故障矩阵)中首次写入和入队分支，P5 复验恢复。
- 优雅退出收到 SIGTERM 后停止接入，立即处理尾批并在退出期限内复核和提交。到期未确认的记录不得报告成功。
- P3 按 [ADR-004](../docs/adr/ADR-004-sensitive-data-boundary.md) 验证路径凭证。对原值文本计算 SHA-256，按 `path_token_hash` 匹配已登记端点。未知或已替换值返回 404，不写业务表。不得缓存已失效的凭证映射。
- 代理、应用、异常和指标只使用固定路由名，所有状态码均不得暴露实际路径、摘要或请求体。原始事件仍按既定策略持久化。
- [ADR-007](../docs/adr/ADR-007-safe-logging-and-errors.md) 的接入日志待实现。接入失败按固定入口与错误码定位，未匹配用 `unmatched`。禁止将分帧缓冲、源报文或非法请求行写入日志。只在核实归属后记录业务 ID，不能因日志故障改变持久化或 202 语义。P3、P8 验证 TC-LOG-014。

## 批次与容量（P3 待实现）

[DEC-025](../docs/ARCHITECTURE.md#原始日志批量写入) 规定 Syslog 每个端点默认满 100 条或从首条起满 100 毫秒就安排写入。HTTP 每请求独立提交。进程共用条数与字节预算，覆盖等待、写入和重试。容量不足时 TCP 暂停读取、UDP 丢弃并计数、HTTP 返回 503。未提交的输入没有本地磁盘副本。验收见[批量写入用例](../docs/TEST_PLAN.md#批量写入验收)。

## 变更记录

- 2026-12-24 · V1.7 · 记录进程启停、配置失败与参数错误的实测边界。
- 2026-12-15 · V1.6 · DEC-025 说明凑批和退出边界。
- 2026-12-14 · V1.5 · DEC-024 明确来源判断、拒收和写入前复核。
- 2026-12-14 · V1.4 · DEC-021 明确 T1 同时保存元数据和正文。
- 2026-12-14 · V1.3 · DEC-020 明确首次入队、提交结果未知和 Processor 补偿边界，待实现。
- 2026-12-14 · V1.2 · P0.6-06-B 补充接入失败与固定路由日志约束。
- 2026-12-13 · V1.1 · P0.6-03 补充路径凭证摘要与日志要求。
