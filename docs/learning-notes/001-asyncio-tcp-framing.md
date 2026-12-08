# 001 asyncio 与 TCP 字节流 framing

> 状态：设计意图（未实现）
> 关联代码：计划路径 `collector/syslog/tcp_listener.py`、`collector/common/framing.py`
> 关联文档：[ARCHITECTURE.md](../ARCHITECTURE.md) §4.1.1、[TEST_PLAN.md](../TEST_PLAN.md) `TC-COL-003~007`
> 最后更新：2026-12-08

## 1. 这个技术解决什么问题

TCP 只保证"字节按序到达"，**不保证任何消息边界**。设备发三条日志，服务端可能一次 `read()` 收到半条，也可能收到两条半。Syslog over TCP 的边界完全由应用层协议约定（RFC 6587 的 octet-counting，或业界事实标准"一行一条"）。

asyncio 解决的是另一个问题：几百上千个并发连接如果每个用一条线程，线程栈和上下文切换成本会让单机撑不住。`asyncio` 用单线程事件循环 + 协程，把"等待网络"的时间让给别人。

这两件事必须一起处理：**用 asyncio 拿到并发能力，同时自己实现 framing 拿回消息边界。**

## 2. 为什么本项目需要它

Collector 要同时接 MSSP 几十个客户的上百台设备，全是长连接 Syslog TCP。阻塞式 `socket.recv` + 线程模型在这个规模下会先被 FD 和线程数卡住。

而 framing 是这个项目**最容易被写错**的地方：一次 `read()` 不等于一条日志。写错的典型症状是——日志被截断成两条、最后一条永远不完整、高峰期丢尾部、数据库里出现半截 JSON。

## 3. 替代方案与放弃原因

| 方案 | 为什么不用 |
|---|---|
| 每条连接一个线程 + `socket.makefile()` 按行读 | 连接数上千后线程切换开销大；`makefile` 掩盖了残留缓冲的真实行为，出错难排查 |
| 直接用现成 syslog 服务（rsyslog / syslog-ng） | 需要把日志再转一道才进我们的链路，且无法做租户/设备级限流与来源识别（那是本产品的核心价值） |
| 用 `asyncio.start_server` 的 `readline()` | **它只处理了换行分隔**，超长行会抛 `LimitOverrunError`，且无法支持 octet-counting，也拿不到"连接关闭时残留了什么"的控制权 |
| 用 UDP 回避 framing | UDP 有天然消息边界，但会丢包；产品要求 TCP 可靠接入，UDP 只是补充 |

## 4. 当前实现的关键位置（计划）

```
collector/syslog/tcp_listener.py   start_server(handle_client)；连接生命周期、并发上限、空闲超时
collector/common/framing.py        NewlineFramer / OctetCountingFramer：feed(bytes) -> [messages]
collector/common/queue.py          有界队列 + 背压
```

设计要点：

- 每个连接持有**独立的 buffer**（`bytearray`），`feed()` 追加、切分、把剩余留在 buffer。
- `NewlineFramer`：按 `\n` 切分；`\r\n` 先去 `\r`；空行跳过并计数。
- `OctetCountingFramer`：读 `MSG-LEN SP`，解析出长度后等够 `len` 字节再吐出一条；长度非法则判定流损坏，主动断开并计数（**不要尝试"猜"重新同步**，那只会制造脏数据）。
- 单条上限 `max_message_bytes`（默认 64 KiB）：超限时**显式选择**截断（保留前缀 + 标记 `truncated`）或丢弃并计数。二选一写进配置与文档，不允许两种行为在不同代码路径里各写一套。
- 背压：读循环里 `await queue.put()`，队列满时自然停止 `read()`，内核 TCP 窗口收缩，压力回传给发送方。这是 asyncio 下最省事也最正确的反压方式。
- 连接关闭时 buffer 非空 → 按"不完整消息"处理（默认计数 + 记一条 warn，不落库），因为半条日志进库会污染解析统计。

## 5. 失败场景

| 场景 | 现象 | 靠什么发现 |
|---|---|---|
| 半包 | 一条日志被拆成两条入库 | `message_bytes` 异常小、解析隔离率高 |
| 粘包 | 两条日志合成一条，第二条丢失 | 隔离率突增、字段出现两个 `=` 混在一起 |
| 超长消息 | 内存暴涨 / 截断后解析失败 | `collector_oversize_total` |
| 客户端异常断开 | 残留 buffer 里的半条被丢 | 关闭时 warn 日志 + 计数 |
| 慢消费者 | 队列堆积、接收延迟上升 | `collector_queue_depth` |
| octet-counting 长度错 | 流永久错位，后续全部乱 | 主动断开 + 重连计数 |

## 6. 如何测试

- `TC-COL-004` 半包：客户端分两次 `write`，断言只入库 1 条且内容完整。
- `TC-COL-005` 粘包：一次 `write` 三条，断言入库 3 条，顺序正确。
- `TC-COL-006` 关闭时残留：断言不落库、计数 +1。
- `TC-COL-007` octet-counting：构造长度前缀，含非法长度分支。
- `TC-COL-014` 并发连接：100 连接跑完检查 fd 数与内存不增长。

测试要直接操作 socket，不要 mock `read()`——mock 掉就测不到真实的切包行为。

## 7. 当前限制（必须诚实）

- UDP 无论如何都不保证送达，产品文档不得承诺不丢。
- TCP 只能保证"连接内有序"，断连瞬间在内核缓冲里未读的数据会丢，这是 TCP 语义决定的，不是实现缺陷。
- 单进程 asyncio 受单核 CPU 限制；解析与日志 IO 如果跑在同一循环里会拖慢接收。V1 通过"Collector 只做接收 + 落库，解析交给 Processor 进程"来隔离，但落库仍是同进程异步 IO。
- 超长消息选择截断时，下游可能拿到不完整记录——必须在事件里标注 `truncated`，否则无法解释。

## 8. 规模扩大后怎么演进

1. 接收成为瓶颈 → 多 collector 实例（无状态，端口按设备/租户分配或用四层负载均衡剥离）。
2. 落库成为瓶颈 → 批量写 + 本地 spool 兜底（`OPEN-002` 方案 C）。
3. TLS 需求 → `ssl=context` 挂在 `start_server` 上，注意握手开销与 CPU。
4. 单机连接数上限 → 调整 `ulimit`、使用 `SO_REUSEPORT` 多进程共享端口。
