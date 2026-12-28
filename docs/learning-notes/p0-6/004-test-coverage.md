# P0.6 开发准备 / 测试覆盖率

> 文档版本：V1.1
> 文档状态：部分实现
> 最后更新：2026-12-28
> 上级索引：[学习地图](../README.md)　｜　[开发计划 · P0.6-06-A](../../DEVELOPMENT_PLAN.md#p06-基线整改与开发准备)

从一个能通过的健康检查测试出发，看看它还漏掉了什么。报告数字来自当时的代码版本。

```mermaid
flowchart TD
    handler["同一个就绪接口"] --> fail["依赖未初始化"]
    handler --> success["两个真实依赖均可用"]
    fail --> ran["当时的单测验证了 503"]
    success --> pending["还需验证 200 和正文"]
    ran --> gap["行全跑过，仍缺成功场景"]
    pending --> gap
```

## 行覆盖率 100% 还缺什么

**P0.6-06-A · 测试 · 历史覆盖率报告**　[后端分层覆盖率](../../TEST_PLAN.md#后端分层覆盖率)　｜　原第 11 课

你给 Vue 写了 `ready ? '就绪' : '未就绪'`。只传一次 false，这行也执行过了。覆盖率报告里的“执行过”能告诉你测试走到了哪里，却无法告诉你 true 时页面有没有写反。

[2026-12-20 的分层报告](../../TEST_PLAN.md#后端分层覆盖率)里，health.py 当时的 20 行都跑过。当时只用依赖未初始化的情况检查了就绪接口。下面摘的是**当前**[单测](../../../backend/tests/unit/test_health.py)，它向进程内 FastAPI 发请求，输入是两项都未初始化，目标是精确核对 503 和每项结果。

**读源码**　[test_health.py · test_readyz_is_503_when_dependencies_uninitialized](../../../backend/tests/unit/test_health.py#L54-L64)

```python
# 这里在异步测试函数内部，client 已经由 Pytest 准备好。
    # client 像前端的请求工具。await 等待 GET 返回响应对象，这里无需起真实端口。
    resp = await client.get("/readyz")

    # assert 要求状态码恰好为 503。500 和 200 都不能算通过。
    assert resp.status_code == 503
    # httpx 的 json() 把已经读到的响应正文解析成字典，和浏览器 fetch 的异步 json() 有区别。
    body = resp.json()
    # 检查整体状态，防止响应头报故障，正文却写着就绪。
    assert body["status"] == "not_ready"
    # 按键逐层取数据库状态。is False 要求它确实是布尔假值。
    assert body["dependencies"]["postgres"]["ok"] is False
    # 同样独立检查 Redis 的状态。
    assert body["dependencies"]["redis"]["ok"] is False
    # 比较整个依赖字典，多出异常详情也会触发失败。
    assert body["dependencies"] == {
        # 数据库只有真假值和固定公开说明。
        "postgres": {"ok": False, "detail": "unavailable"},
        # Redis 使用同样的约定。
        "redis": {"ok": False, "detail": "unavailable"},
    # 结束字典。只有实际值与预期内容一致，这一组断言才通过。
    }
```

**试着找遗漏**　两项都不可用，返回 503，以上检查全过。假如有人把实现写成“永远返回 503 和两个不可用”，这一个测试仍然会通过。后来 [第 35 轮](../../TEST_PLAN.md#就绪探针单元验证)用模拟结果补测了四种组合，包括两项都正常应返回 200。模拟能检查判断逻辑，真实连接仍需单独验证。

**思考题**　能据此说 PostgreSQL 和 Redis 都可用时，`/readyz` 一定返回 200 吗？

**参考答案**　不能。行覆盖率只记录哪些行执行过。还要在隔离环境中连接两个真实依赖，验证响应码、状态和两个依赖的结果。这条探活安排在 07。

**可选练习**　打开[2026-12-20 报告](../../TEST_PLAN.md#后端分层覆盖率)，找出一个完全没运行的入口。参考答案是 `collector/__main__.py`，两层都缺 22 行。

## 变更记录

- 2026-12-28 · V1.1 · 图解就绪检查的两种输入。

- 2026-12-27 · V1.0 · 从原学习目录按模块整理，沿用原课的源码和验证记录。
