# collector —— 日志接入进程

> 状态：**未实现**（P3）
> 上级：[README](../README.md)　｜　设计：[ARCHITECTURE §4.1](../docs/ARCHITECTURE.md)　｜　笔记：[001 asyncio 与 framing](../docs/learning-notes/001-asyncio-tcp-framing.md)

## 职责

一个 asyncio 独立进程，负责把日志**收进来、落库、入队**：

1. 监听 Syslog UDP / Syslog TCP / HTTP Webhook。
2. 处理 TCP 字节流 framing（半包、粘包、超长）。
3. 来源识别：判断这条日志属于哪个租户的哪台设备。
4. 长度与速率限制、有界队列背压。
5. 写 `raw_events`（状态 `raw_persisted`）。
6. 入队 Redis Streams；失败只计数，不阻塞持久化。

## 边界（越界即错）

- **不解析业务字段**，不做字段映射（那是 `processor/`）。
- **不发下游**（那是 `dispatcher/`）。
- **不直接改动配置**，只读设备/端点/接入配置。
- 识别不出归属的数据不得默认落到某租户，必须走"未知来源"分支。

## 目录

```
syslog/      udp_listener.py / tcp_listener.py
http/        webhook.py（/ingest/{path_token}）
common/      framing.py（NewlineFramer / OctetCountingFramer）、queue.py（有界队列）、
             source_resolver.py（来源识别）、raw_writer.py（批量/单条写入）
tests/       unit + integration
```

## 关键约束

- 一次 `read()` ≠ 一条日志，逐连接独立缓冲。
- 所有队列必须有容量与满时行为；无界队列视为 bug。
- UDP 不承诺不丢；超长与丢弃必须计数并暴露指标。
- Redis 不可用时仍要能落库（`raw_events` 是"不丢"的底座）。
- 优雅退出：SIGTERM 后停止接入，把队列中已接收的数据落库再退出。

## 待定决策

`OPEN-001`（来源识别方式）、`OPEN-002`（写入模式：逐条 / 批量 / 批量+spool），见 [ARCHITECTURE §11](../docs/ARCHITECTURE.md)。
