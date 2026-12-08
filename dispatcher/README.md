# dispatcher —— 下游转发进程

> 状态：**未实现**（P6）
> 上级：[README](../README.md)　｜　设计：[ARCHITECTURE §4.4 §6.4](../docs/ARCHITECTURE.md)　｜　接口：[API_SPEC §7](../docs/API_SPEC.md)

## 职责

把标准化事件投递到客户现有 SIEM / SOC：

1. 扫描 `normalized_events` 中待投递事件，按租户的目标配置生成 `delivery_records`。
2. HTTP / Syslog 输出，一次尝试一条记录。
3. 失败分类 → 指数退避 → 超过上限进死信。
4. 记录每次尝试（`delivery_attempts`）、状态与响应摘要（脱敏）。

## 边界（越界即错）

- **不重新解析**，不改事件内容。
- **不改目标配置**（由 backend 管理）。
- 投递失败**不回滚**已生成的事件，也不阻塞原始日志链路。
- 不向 UI 暴露凭证；解密只在发送瞬间进行。

## 目录

```
outputs/    http_output.py / syslog_output.py（按 OPEN-005 定稿的格式）
retry/      backoff.py（退避计算）/ dead_letter.py / scheduler.py（扫描与并发控制）
tests/      unit（退避、分类）+ integration（模拟下游）
```

## 关键约束

- **投递状态是 (event, destination) 维度**，不是事件维度；一个事件多目标时互不影响。
- 只对**可恢复**错误重试（超时、连接拒绝、部分 5xx）；4xx 认证/参数错误快速失败进死信。
- 退避有上限，**死信不允许无限自动重试**；手动重试必须写审计。
- 每次尝试都要留时间与错误分类，只存最后一次失败无法定位问题。
- 承诺是**至少一次**：下游不支持幂等键时，超时可能造成重复投递——这条限制必须写进文档，不得宣称精确一次。
- 单目标慢/挂不得拖垮其他目标（按目标隔离并发与速率）。

## 待定决策

`OPEN-005`（Syslog 输出格式：raw / json / cef），见 [ARCHITECTURE §11](../docs/ARCHITECTURE.md)。
