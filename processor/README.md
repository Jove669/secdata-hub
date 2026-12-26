# processor —— 解析与标准化进程

> 文档版本：V1.7
> 文档状态：部分实现
> 最后更新：2026-12-24
> 上级索引：[README](../README.md)　｜　设计：[ARCHITECTURE §4.3 §7](../docs/ARCHITECTURE.md)　｜　笔记：[002 Streams](../docs/learning-notes/002-redis-streams-reliability.md)、[003 模板版本化](../docs/learning-notes/003-parser-template-versioning.md)

`python -m processor --once` 可验证进程入口。解析计划在 P4 实现，消费与恢复计划在 P5 实现。

[独立进程验证](../docs/TEST_PLAN.md#独立进程启停验证)覆盖 JSON 和控制台。默认 INFO 下，带 `--once` 记录启动和退出，省略时记录启动和未实现警告，两者均退出 0。配置读取失败只报 `processor: startup_failed` 并退出 1，未知参数只报 `processor: invalid_arguments` 并退出 2。

## V1 目标职责

消费 Redis Streams 中的待处理任务，把原始日志变成标准事件：

1. 读取新消息或认领 Pending，按 `raw_event_id` 复核 PostgreSQL 中的租户与设备归属。
2. T2 按[DEC-027](../docs/ARCHITECTURE.md#设备模板绑定)在领取事务中固定绑定。提交后按模板 ID 和版本加载规则，重领沿用旧选择。
3. 事务外解析 JSON、KV 或 Syslog，完成字段映射和 Schema 校验。
4. T3 锁定原始记录，复核处理者、代次和有效期，同事务提交标准事件、隔离或处理死信与相应终态。
5. 核实结果与终态一致后按 Stream ID 确认。暂时故障保留 Pending，按预算退避。
6. 独立扫描补投到期通知并回收过期租约。Redis 消息被裁剪后仍须能恢复任务。

## 边界（越界即错）

- **不接收网络日志**（`collector/`）。
- **不修改模板配置**，只读已发布版本。
- **不发送下游**（`dispatcher/`）。
- 按[原始 ID、设备和租户](../docs/DATA_MODEL.md#原始正文与元数据)读取唯一正文，禁止改写或清理。待处理记录缺正文须告警且不 ACK。终态重复通知可在核实合法清理标记、结果与归属后补 ACK。

## 目录

```
parsers/       json_parser.py / kv_parser.py / syslog_parser.py，统一协议 parse(text, config)
normalizers/   mapper.py：源字段 → 统一 Schema 路径 + 类型转换 + 默认值
validators/    validator.py：必填 / 类型 / 枚举校验
queue/         consumer.py（消费循环）/ reclaimer.py（XAUTOCLAIM）/ compensator.py（补偿扫描）
common/        template_loader.py（缓存）、errors.py（ParseError + classify_error）
tests/         unit + integration
```

## 关键约束

- **幂等**　有效处理者才能提交。唯一冲突先回滚，提交结果未知时换连接核验。状态、结果或归属有矛盾时告警，不 ACK。见 [DEC-020](../docs/ARCHITECTURE.md#处理事务与确认)。
- **错误分类**　`classify_error()` 集中区分数据隔离、暂时故障退避与处理死信。处理死信停止自动重试，人工恢复须授权并审计。
- **版本固化**　缓存仅保存按模板 ID 与版本区分的不可变规则。首次无绑定或规则非法走处理死信，引用断裂走异常核验。标准和解析隔离结果均记录固定的模板 ID 和版本。
- [DEC-028](../docs/ARCHITECTURE.md#模板发布事务) 由管理面校验发布。Processor 对模板及版本只有读权限。`superseded` 仍可按合法历史绑定加载，缓存未命中也不改用最新版本。
- **时间不伪造**：`@timestamp` 缺失时才用 `received_at` 兜底，并标 `event_time_source`。
- **原值追溯**　成功标准化的未映射字段进入 `event_data`。失败输入留在原始记录，不复制到隔离错误或运行日志。
- **解析运行日志（待实现）**　按 [ADR-007](../docs/adr/ADR-007-safe-logging-and-errors.md) 通过 `raw_event_id` 和 `event_id` 关联已有记录。每次处理或重试生成独立追踪 ID。仅记录固定阶段、错误码和允许的标识，禁止记录样例、解析片段或异常原文。隔离字段另按 DATA_MODEL 的安全说明和原因码保存。日志故障不改变 ACK 或重试规则。P4、P5 分步验证 TC-LOG-015。

## 隔离与恢复边界

按 [DEC-029](../docs/ARCHITECTURE.md#隔离终态与处置) 在 T3 写入 `open`、`retryable=false` 和唯一隔离结果。重复消息只复核终态与结果，符合条件才 ACK。模板变更不重算，Processor 不执行处置或清理。[P5-07](../docs/DEVELOPMENT_PLAN.md) 的人工恢复只适用于处理死信，授权入口未定前禁止执行。

## 变更记录

- 2026-12-24 · V1.7 · 记录进程启停、配置失败与参数错误的实测边界。
- 2026-12-16 · V1.6 · DEC-029 区分隔离终态和死信恢复。
- 2026-12-16 · V1.5 · DEC-028 明确只读历史规则与缓存要求。
- 2026-12-16 · V1.4 · DEC-027 明确选版时机和异常处理。
- 2026-12-14 · V1.3 · DEC-021 区分已清理与异常缺失的正文。
- 2026-12-14 · V1.2 · DEC-020 明确补偿、过期回收、处理死信、结果复核与 ACK，待实现。
- 2026-12-14 · V1.1 · P0.6-06-B 补充解析错误与重试日志约束。
