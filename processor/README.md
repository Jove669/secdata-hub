# processor —— 解析与标准化进程

> 状态：**未实现**（P4 解析、P5 可靠性）
> 上级：[README](../README.md)　｜　设计：[ARCHITECTURE §4.3 §7](../docs/ARCHITECTURE.md)　｜　笔记：[002 Streams](../docs/learning-notes/002-redis-streams-reliability.md)、[003 模板版本化](../docs/learning-notes/003-parser-template-versioning.md)

## 职责

消费 Redis Streams 中的待处理任务，把原始日志变成标准事件：

1. `XREADGROUP` 消费，按 `raw_event_id` 取原始日志。
2. 加载设备绑定的模板版本（内存缓存）。
3. 解析（JSON / KV / Syslog）→ 字段映射 + 类型转换 → Schema 校验。
4. 成功写 `normalized_events`（固化模板版本号），失败写 `quarantined_events`。
5. 更新 `raw_events.status`，成功后才 `XACK`。
6. Pending 认领、有限重试、错误分类。

## 边界（越界即错）

- **不接收网络日志**（`collector/`）。
- **不修改模板配置**，只读已发布版本。
- **不发送下游**（`dispatcher/`）。
- 不改原始日志正文——`raw_message` 是不可变证据。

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

- **幂等**：一条 `raw_event_id` 至多产出一条标准事件，靠 `UNIQUE(raw_event_id)`；遇到冲突视为已处理成功并 ACK。
- **错误分类唯一入口**：可恢复（不 ACK / 重试）与不可恢复（进隔离 / ACK）只能由一个 `classify_error()` 判定，禁止散落 if-else。
- **版本固化**：事件必须记录 `parser_template_version`，且不随模板升级变化。
- **时间不伪造**：`@timestamp` 缺失时才用 `received_at` 兜底，并标 `event_time_source`。
- **未映射字段不丢**：全部进 `event_data`。

## 待定决策

`OPEN-004`（补偿扫描并发领取），见 [ARCHITECTURE §11](../docs/ARCHITECTURE.md)；`OPEN-006` `OPEN-007`（模板绑定与不可变性），见 [DATA_MODEL §14.2](../docs/DATA_MODEL.md)。
