# 002 Redis Streams 可靠性：消费组、ACK、Pending、补偿

> 状态：设计意图（未实现）
> 关联代码：计划路径 `processor/queue/stream_consumer.py`、`processor/queue/reclaimer.py`、`collector/queue/producer.py`、`backend/app/modules/…`（补偿扫描任务）
> 关联文档：[ARCHITECTURE.md](../ARCHITECTURE.md) §4.2 §6、[TEST_PLAN.md](../TEST_PLAN.md) `TC-MQ-*` `DR-01/03/06/10`
> 最后更新：2026-12-08

## 1. 这个技术解决什么问题

三个问题，缺一不可：

1. **解耦**：接收（Collector）必须尽快返回，不能在收到日志的瞬间等数据库解析完。中间需要一个缓冲区。
2. **不丢**：消费者崩溃时，正在处理的消息不能人间蒸发。
3. **可重复消费而不出错**：至少一次投递意味着同一条消息可能被处理两次，业务结果必须只出现一次。

Redis Streams 提供了前两个的**机制**（Consumer Group + Pending Entries List + `XACK` + `XAUTOCLAIM`），第三个（幂等）必须由数据库约束保证——Streams 帮不了你。

## 2. 为什么本项目需要它

`PRODUCT_PLAN.md` §2.1 明确要求"Redis Streams 异步处理"和"转发重试、死信"。这是 V1 的技术核心，也是验收里权重最高的部分（消费者异常退出恢复、重复消费测试）。

不用它行不行？技术上可以：Collector 直接同步调 Processor 逻辑。但那样接收吞吐会被解析速度绑死，且崩溃就丢数据。用 Celery？它面向任务队列，重试语义是"任务级"的，与"消息级 Pending 恢复"不是一回事，且 `PRODUCT_PLAN.md` 明确禁止 Celery 承担主链路可靠性。

## 3. 替代方案与放弃原因

| 方案 | 放弃原因 |
|---|---|
| Kafka | 部署重（需 ZK/KRaft）、私有化单机场景过度；V1 吞吐不需要分区并行 |
| RabbitMQ | 需要额外组件，且"未 ACK 消息重新投递"的运维可视化不如 Streams 的 Pending 直观 |
| PostgreSQL 表当队列（`SELECT ... FOR UPDATE SKIP LOCKED`） | **其实可以**：少一个组件，事务边界更干净。代价是高吞吐下轮询空转、清理膨胀、表膨胀。V1 选 Streams 是为了"消息缓冲"与"业务表"分离；注意本项目**仍然**用 PG 状态 + 补偿扫描兜底，所以 PG 队列并不吃亏——这是 `OPEN-004` 值得重新评估的地方 |
| 进程内 `asyncio.Queue` | 进程重启即丢，不满足要求 |

## 4. 当前实现的关键位置（计划）

```
collector/queue/producer.py        XADD（失败不阻塞持久化）
processor/queue/stream_consumer.py XREADGROUP / XACK / 批量与并发控制 / 优雅退出
processor/queue/reclaimer.py       XAUTOCLAIM：认领空闲超阈值的 Pending
processor/queue/compensator.py     扫描 raw_events 状态兜底重投
```

关键设计（必须与 `ARCHITECTURE.md` §4.2 一致）：

1. **先写 PG 再 XADD**。`raw_events` 是"不丢"的底座，Stream 只是加速通道。Redis 挂了，数据仍在库里。
2. XADD 失败**不报错给上级**，只计数 + 结构化日志，由补偿扫描收敛。
3. 消息载荷只放 `raw_event_id`（可选带 `tenant_id` 便于分片），不放日志正文——Stream 会被 `MAXLEN` 裁剪，正文必须在库里。
4. 消费：`XREADGROUP GROUP g c COUNT n BLOCK ms STREAMS s >`，逐条处理，**成功后才 XACK**。
5. `XAUTOCLAIM` 认领：`min-idle-time` 要大于正常处理 P99（否则会抢走正在处理的消息，造成双处理——虽然幂等能吸收，但浪费资源）。
6. 补偿扫描：`status='RAW_PERSISTED' AND enqueued_at < now()-interval`（或 `updated_at`），用条件更新领取，防并发重复。
7. 优雅退出：收到 SIGTERM 后停止 `XREADGROUP`，把当前批处理完再退出，避免"读了没处理"的 Pending 堆积。

## 5. 失败场景

| 场景 | 会发生什么 | 应对 |
|---|---|---|
| 消费者处理到一半被 kill -9 | 消息留在 Pending，无人 ACK | `XAUTOCLAIM` 在 idle 超阈值后认领重试 |
| Redis 挂了 | XADD 失败，日志已在 PG 为 `raw_persisted` | 补偿扫描在 Redis 恢复后重投 |
| 同一条被处理两次 | 第二次会试图插第二条事件 | `UNIQUE(raw_event_id)` 拦下，捕获冲突 → 视为成功 → ACK |
| 补偿扫描与正常入队撞车 | 同一 `raw_event_id` 入队两次 | 同上，幂等吸收；同时用条件更新减少撞车概率 |
| Redis 重启 | AOF 恢复后 Pending 是否还在，取决于 `appendfsync` 策略 | **必须实测**（`DR-10`），把观察结果写进本笔记而不是假设 |
| 消息被 `MAXLEN` 裁剪掉但没处理 | 该 `raw_event_id` 永远停在 `raw_persisted` | 补偿扫描就是兜底；这也说明"Stream 有裁剪"是设计前提，不是 bug |
| 消费太慢导致 Pending 堆积 | 内存与延迟上升，Pending 老化 | 监控 `pending_oldest_age_seconds`，扩容消费者或限流接入 |

## 6. 如何测试

| 用例 | 验证点 |
|---|---|
| `TC-MQ-001` | 正常链路：处理后 raw 状态更新 + 已 ACK + Pending 为 0 |
| `TC-MQ-002` | kill -9 后重启，消息被认领，事件只出现一次 |
| `TC-MQ-004` | 手工重复 XADD，断言事件数为 1 |
| `TC-MQ-005` | 并发投递同一 id，断言只有一个 worker 拿到处理权 |
| `TC-MQ-006` | `docker pause redis`，断言 PG 有数据、计数上升、恢复后收敛 |
| `TC-MQ-007` / `DR-10` | `docker restart redis`，记录 Pending 是否保留（实测结果必须回填本笔记） |
| `DR-03` | 处理中强杀，观察 Pending 与最终收敛 |

测试关键：**断言"最终条数"而不是"过程无重复"**。至少一次语义下重复是正常的，能证明的是"不丢 + 不重"。

## 7. 当前限制（必须诚实写进产品文档）

- 语义是**至少一次**，不是精确一次。下游不支持幂等键时，网络超时会造成"下游已收到但本端判失败"的重复投递，这是不可消除的风险，只能记录并提示。
- Redis 不是数据库。`MAXLEN` 裁剪、AOF `everysec` 都可能丢最近 1 秒的写入。因此**Stream 绝不能是唯一记录**——本项目靠 PG 兜底正是为此。
- `XAUTOCLAIM` 的 idle 阈值是经验参数，需要在真实负载下调整，不是固定最优值。
- 单 Stream 是单 key，无法水平分片；消费者数量增加受单 key 吞吐限制（V1 可接受）。
- 补偿扫描周期决定"Redis 失败后的最大恢复延迟"，这个延迟必须写进运维文档，不能声称"即时恢复"。

## 8. 规模扩大后怎么演进

1. 单 Stream 吞吐到瓶颈 → 按 `tenant_id` 分多个 Stream（哈希），消费者按组订阅。
2. 延迟要求变高 → 缩短 BLOCK 周期 + 增大 COUNT，或用 `XADD` 后主动触发（当前不需要）。
3. 需要长期留存与重放 → 引入 Kafka（需先在 `ARCHITECTURE.md` 记决策）。
4. 想减少组件 → 迁移到 PG `SKIP LOCKED` 队列，去掉 Redis 依赖（代价见 §3）。
