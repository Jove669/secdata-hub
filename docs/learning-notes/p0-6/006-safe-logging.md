# P0.6 开发准备 / 运行日志与脱敏

> 文档版本：V1.1
> 文档状态：部分实现
> 最后更新：2026-12-28
> 上级索引：[学习地图](../README.md)　｜　[开发计划 · P0.6-06-B](../../DEVELOPMENT_PLAN.md#p06-基线整改与开发准备)

一条日志从选择字段到写出，可能遇到非法输入或写入中断。选一处看它如何失败，再看哪些信息还能保留。

```mermaid
flowchart TD
    fields["事件名、请求编号和其他输入"] --> select["按允许的字段逐项检查"]
    select -->|"密码或非法编号"| omit["丢弃该字段"]
    select -->|"合规字段"| write["写到标准输出"]
    write -->|"写入中断"| count["记录失败次数，不重发整行"]
    write -->|"完整写出并刷新"| ok["可用于排障"]
```

**按问题选读**　[日志里为什么没有密码](006-safe-logging.md#日志里为什么没有密码) · [请求编号多一个字符，测试怎么发现错误](006-safe-logging.md#请求编号多一个字符测试怎么发现错误) · [日志只写了一半，还要重试吗](006-safe-logging.md#日志只写了一半还要重试吗)

## 日志里为什么没有密码

**P0.6-06-B · 后端 · 进程内测试**　[TC-LOG-001、TC-SEC-001](../../TEST_PLAN.md#日志字段过滤验证)　｜　原第 15 课

Vue 提交资料时，如果先复制 `{ ...form }` 再删除 password，新加的 backupPassword 很容易被一起提交。只组装 `{ nickname: form.nickname }` 就没有这个问题。Collector 的[启动日志](../../../collector/__main__.py#L34-L39)也要从一堆输入里挑出允许打印的字段。

structlog 把一次日志调用整理成字典。下面的函数接收已经确定的服务名、级别和输入字典，输出一份只含四项的新字典。之后调用方才会补充可信编号并转成 JSON 或控制台文字。前端的例子只用来解释选字段，服务名和级别由后端控制。

**读源码**　[core/logging.py · _safe_record](../../../backend/app/core/logging.py#L96-L109)

```python
# fields 的键是字符串，值可以是任意对象。返回字典则要求键和值都是字符串。
def _safe_record(service: str, level: str, fields: dict[str, Any]) -> dict[str, str]:
    # get 按键取出事件名，缺失时得到 None，不会因为没有这个键而抛错。
    operation = fields.get("event")
    # 先检查类型再查集合，避免对未知对象执行哈希、比较或字符串转换。
    # or 先排除不是真正字符串的对象，再检查当前服务是否登记了这项操作。
    if type(operation) is not str or operation not in _OPERATIONS[service]:
        # raise 中止本次构造，用固定原因通知上层，不把未知事件名塞进异常。
        raise ValueError("unregistered log operation")
    # 如果还带有位置参数，格式化消息可能会读到不该打印的对象。
    if "positional_args" in fields:
        # 拒绝展开它们，交给外层处理失败。
        raise ValueError("log format arguments are not allowed")
    # 从空白记录开始选字段。异常、堆栈和嵌套对象都不会交给渲染器。
    # 从空白结果组装，未知字段没有机会被复制进来。
    return {
        # 取当前 UTC 时间并转成标准时间字符串。
        "timestamp": datetime.now(UTC).isoformat(),
        # 用处理器确定的级别，忽略输入字典里的同名键。
        "level": level,
        # 使用启动时核验过的服务名。
        "service": service,
        # 只放通过登记检查的事件名称。
        "operation": operation,
        # 返回这四个值。这个函数本身不向终端写入。
    }
```

**教学输入**　调用 `log.info("backend_started", backupPassword="demo", service="fake")`。服务实际是 backend，输出只有时间、info、backend、backend_started。若事件名换成未登记的 `user demo`，外层只生成一次 `log_sanitization_failed`。代价是新增诊断字段需要登记。

[测试](../../../backend/tests/unit/test_safe_logging.py)用 `assert record == expected` 比较完整结果，多出敏感值或缺少定位字段都会失败。[当轮实测](../../TEST_PLAN.md#日志字段过滤验证)为 10 条通过。

**思考题**　如果额外传入 operation="other"，输出操作名会被覆盖吗？

**参考答案**　不会。函数从 event 读取事件名，通过检查后使用局部变量 operation。输入字典中同名的 operation 没有被复制。

**可选练习**　假设在 backend 中记录 processor_started，预测哪一个条件会拒绝它。

---

## 请求编号多一个字符，测试怎么发现错误

**P0.6-06-B · 测试 · 进程内测试**　[TC-LOG-002](../../TEST_PLAN.md#日志输入边界验证)　｜　原第 16 课

Vue 的输入框限制 64 个字符，你可能会测试第 65 个字符能不能输入。后端日志还要防一个更隐蔽的问题。若把过长编号切成 `rid[:64]`，它可能恰好等于另一次合法请求的编号。

测试的输入 `valid = "req-" + "a" * 60` 对应 JS 的 `"req-" + "a".repeat(60)`，一共 64 个字符。目标是正常编号完整保留，非法编号整个省略。这里绕过 HTTP 入口，直接把测试值放进日志上下文，因此不会触发[HTTP 入口的自动替换](005-request-tracing.md#前端怎么拿到一次请求的编号)。

**读源码**　[test_safe_logging.py · test_request_id_is_kept_whole_or_omitted](../../../backend/tests/unit/test_safe_logging.py#L221-L235)

```python
    # 循环依次尝试合法值、超长值、带换行、制表符和空字符的值。
    for rid in (valid, valid + "b", "req-line\r\nprivate/control", "req-tab\t", "req-\x00"):
        # 每次建立自己的临时上下文，离开时恢复。
        with trace_context(rid):
            # 保存服务端真实生成的追踪编号，作为比对依据。
            trace = trace_id_ctx.get()
            # 故意传两个假编号，看它们会不会挤掉上下文里的真值。
            log.info("backend_started", request_id="req-fake", trace_id="private/trace")
        # capsys 是 Pytest 提供的捕获工具。readouterr 取出这次的标准输出和标准错误，并清空本次缓冲。
        out, err = capsys.readouterr()
        # assert 要求没有错误输出。
        assert err == ""
        # 左边末尾的逗号要求右边刚好有一行，少打或多打都会失败。
        (line,) = out.splitlines()
        # 确认追踪编号确实存在，不能用空值作对照。
        assert trace
        # 只有第一种输入合法。
        if rid == valid:
            # 检查完整日志，必须同时带合法请求编号和真实追踪编号。
            _assert_info_line(line, fmt, request_id=rid, trace_id=trace)
        # 其余值都进入拒绝分支。
        else:
            # 仍要有正常事件和追踪编号，不能为了安全把整条日志丢掉。
            _assert_info_line(line, fmt, trace_id=trace)
            # 65 字符的值截掉末尾也能通过格式检查，必须连合法前缀一起排除。
            # 检查原文和合法前缀都没出现，抓住偷偷截短的情况。
            _assert_absent(out, rid, valid)
        # 每轮都检查伪造编号和控制字符后的合成标记没有混入。
        _assert_absent(out, "req-fake", "private/trace", "private/control")
```

**对照两次**　合法值简写为 A。传 A 时看到 A 和追踪编号。传 A 加 b 时只保留追踪编号。若误用切片，第二次又会出现 A，完整字段比较就会失败。代价是非法请求编号不能用于检索，需要依靠服务端追踪编号。见[输入边界实测](../../TEST_PLAN.md#日志输入边界验证)。

**思考题**　只检查“输出里找不到完整的 65 字符编号”，能发现截短的错误吗？

**参考答案**　不能。截成 64 个字符后，原本 65 个字符的编号确实消失了。还要检查请求编号字段整体消失，同时确认其他合法字段仍在。

**可选练习**　把 `valid + "b"` 换成 `valid + "c"`，先预测会走哪个分支，再说说为什么。

---

## 日志只写了一半，还要重试吗

**P0.6-06-B · 后端 · 进程内测试**　[TC-LOG-008](../../TEST_PLAN.md#日志输出验证)　｜　原第 19 课

假设后端已经准备把“保存成功”发给 Vue，顺手写一条运行日志供开发者排障。这时终端断开了。用户的保存已经完成，如果把日志异常当成保存失败，页面可能提示用户再提交一次。

这是教学场景。项目实际的 [500 处理函数](../../../backend/app/api/errors.py#L50-L53)也要先尝试记录故障，再返回原本的错误。两条路径都需要同一条规则，普通运行日志尽力写出，写失败就计数。下面的函数接收已经过滤好的文本 `message`，返回 `None`，不决定业务结果。

**先猜一次重试的结果**　把一整条日志缩成教学字符串 `OK`。终端先收到了 `O`，写入就中断了。如果从头再发 `OK`，终端可能把两段连成 `OOK`。这叫短写，实际写出的字符少于预期。浏览器的 `console.log` 不告诉你写了几个字符，Python 文本流的 `write` 会返回这个数。

**读源码**　[core/logging.py · _write_line](../../../backend/app/core/logging.py#L137-L151)

```python
    # 函数开头已经排除了重复进入。现在给当前线程做标记，防止输出器自己又打日志。
    _writer.active = True
    # 像 JS 的 try，保护这一次写入和刷新。
    try:
        # 拿到写锁再操作，避免多条日志交错。离开缩进就自动释放锁，提前返回也一样。
        with _write_lock:
            # 取当前标准输出，可能是终端或管道。下次调用会重新取，允许通道恢复。
            stream = sys.stdout
            # 拼上换行符。OK 有两个字符，加换行后期望写出三个。
            line = message + "\n"
            # 只调用一次 write。返回 1 而 len(line) 为 3 时，!= 成立，进入下面分支。
            if stream.write(line) != len(line):
                # 可能已有部分内容写出，重试会重复记录。
                # 用另一把锁把进程内失败次数加一，不往坏掉的出口打印错误。
                _count_failure()
                # 放弃这条记录，返回 None。即使走到这里，退出前也会执行 finally。
                return
            # 完整写入才请流送出缓冲内容。flush 成功通常返回 None，断管时也可能抛错。
            stream.flush()
    # 写入或刷新抛普通异常时进入这里。短写已提前返回，不会再计一次。
    except Exception:
        # 写入和刷新都可能失败。禁止把原文或输出异常再交给日志系统。
        # 给这次抛错加一次计数，到此为止。
        _count_failure()
    # 和 JS 的 finally 一样，成功、提前返回、异常都会执行下面的清理。
    finally:
        # 清掉这个线程的标记，否则下一条新日志也会被误判为重复进入。
        _writer.active = False
```

**按时间走三次**　假设计数是 7。第一次只写出 `O`，返回 1，计数到 8，跳过刷新。第二次写足 3 个字符，刷新却抛错，计数到 9。第三次通道恢复，写入和刷新都成功，计数仍为 9。每次退出，标记都回到 `False`。这个数字说明失败发生了几次，无法告诉你终端究竟收到了哪些字符。

[实测](../../TEST_PLAN.md#日志输出验证)用临时接口验证了成功仍返回 200，业务异常仍返回 500。代价是可能缺失记录或只剩半行。这里没有验证写入永远不返回的情况。

**思考题**　管理员重置密码时，如果强制审计写不进去，也能只计数再返回成功吗？

**参考答案**　不能。普通日志用于排障。强制审计是这项操作成功的条件，按 [ADR-005](../../adr/ADR-005-account-lifecycle-and-audit.md) 的设计，应回滚未提交变更并返回 503。该业务路径仍待实现验证。

**可选练习**　假设 write 直接抛错，说出 flush 是否执行、计数增加几次，以及下一次调用能否进入。

## 变更记录

- 2026-12-28 · V1.1 · 图解运行日志的筛选和写出。

- 2026-12-27 · V1.0 · 从原学习目录按模块整理，沿用原课的源码和验证记录。
