# P0.6 开发准备 / 服务启停与 HTTP 响应

> 文档版本：V1.1
> 文档状态：部分实现
> 最后更新：2026-12-28
> 上级索引：[学习地图](../README.md)　｜　[开发计划 · P0.6-06-B](../../DEVELOPMENT_PLAN.md#p06-基线整改与开发准备)

启动失败时服务器需要收到失败信号。请求已经发出响应头时，浏览器还可能没拿到完整正文。两处都要分清谁已经收到了什么。

```mermaid
flowchart TD
    boot["Uvicorn 启动应用"] -->|"启动失败"| signal["发送固定失败说明，停止启动"]
    boot -->|"启动成功，收到请求"| head["先发送响应头，例如 200"]
    head -->|"正文完整"| complete["浏览器可以读完内容"]
    head -->|"正文中断"| broken["已收到 200，读取正文仍会失败"]
```

**按问题选读**　[怎样报告启动失败又不泄露配置](008-server-lifecycle.md#怎样报告启动失败又不泄露配置) · [收到 200 后为什么正文还会中断](008-server-lifecycle.md#收到-200-后为什么正文还会中断)

## 怎样报告启动失败又不泄露配置

**P0.6-06-B · 后端 · 独立进程测试**　[TC-LOG-009](../../TEST_PLAN.md#独立进程启停验证)　｜　原第 20 课

你在 Vue 页面点刷新，浏览器提示连接失败。去看后端，终端里有一行 `backend: startup_failed`。这时连处理请求的应用都没启动成功，当然也收不到[HTTP 500 错误体](007-api-errors.md#vue-收到的错误是怎么生成的)。那这行字是谁写的？

**先认清消息发给谁**　Uvicorn 是运行 FastAPI 应用的服务器。它启动时会先问应用能否开始工作。应用在 [lifespan](../../../backend/app/main.py#L52-L66) 里创建数据库引擎和 Redis 客户端。FastAPI 底层的 Starlette 会把结果打包成一条消息，交给服务器。两边约好的消息格式叫 ASGI，这里只看启停通知。

把它想成 Vue 子组件触发 `emit("failed", detail)`。父组件可以根据事件名决定停止下一步，还可能把 detail 打印出来。这里也有两部分，`type` 决定服务器怎么做，`message` 可能被打印。类比到此为止，ASGI 把两项放在同一个字典里，发送还要等待完成。

**让直观写法先跑一次**　假设测试把 Redis 地址写成 `sample/bad`。创建客户端时会抛错。你也许想，自己没写 `print(error)`，应该没问题。可是 Starlette 已经把调用堆栈整理成文字，放进失败消息。原样转发给 Uvicorn，终端就会打印这些文字。修复前的测试确实抓到了堆栈。其他配置错误还可能把输入值带出来。

[应用入口](../../../backend/app/main.py#L82-L85)处理启停消息时换了发送函数。这里的 `lambda message: _send_lifespan(send, message)` 就像 JS 的 `message => forward(send, message)`。框架只传一条消息，函数还记着原来通往服务器的 `send`。下面的函数接收两者，负责转发一次，正常结束返回 `None`。

**读源码**　[main.py · _send_lifespan](../../../backend/app/main.py#L69-L76)

```python
# async def 声明异步函数。send 是可调用的发送函数，message 是字符串键的字典。
# Any 表示类型标注没有进一步限制这个值。-> None 表示等待结束后没有业务返回值。
async def _send_lifespan(send: Any, message: dict[str, Any]) -> None:
    # Starlette 已把异常堆栈写进消息，Uvicorn 会原样打印。只保留失败信号和固定原因。
    # 用方括号读必需的 type 字段。缺少它会抛 KeyError，不能猜一个“已启动”。
    kind = message["type"]
    # == 比较字符串的内容。只有启动失败才走这个分支。
    if kind == "lifespan.startup.failed":
        # 让局部变量指向新字典。保留原类型，不复制旧说明或任何附加字段。
        message = {"type": kind, "message": "backend: startup_failed"}
    # elif 相当于 JS 的 else if。关闭出错时要给出另一种提示。
    elif kind == "lifespan.shutdown.failed":
        # 服务器收到的仍然是关闭失败，排查时就不会误以为是启动配置有问题。
        message = {"type": kind, "message": "backend: shutdown_failed"}
    # 缩进退回到 if 外，成功消息也走这里。await 等待发送完成，发送出错会继续向上抛。
    await send(message)
```

**跟着一次启动走**　其余配置不变，只换测试里的 Redis 地址。

- 地址格式正确时，客户端对象创建成功。框架送来 `{"type": "lifespan.startup.complete"}`。两个条件都不成立，原消息到达服务器，它可以继续启动。此时尚未向 Redis 发出 PING，能否连上还要看 `/readyz`。
- 换成 `sample/bad`，初始化失败，应用尝试回收引擎。收到的消息类型变成 `lifespan.startup.failed`。新字典只带这个类型和固定说明。服务器识别失败，打印安全提示并停止启动。测试里没有正常启动记录，进程退出码为 3。

**记住一点**　接收方要靠失败信号做决定，诊断文字可以换成安全的固定值。代价是排障时要自己检查地址格式。这个函数只管传给服务器的启停消息。更早的配置读取失败由[进程入口](../../../backend/app/core/startup.py)处理，实际 HTTP 访问日志见[发送响应时的中断](008-server-lifecycle.md#收到-200-后为什么正文还会中断)。见[本轮实测](../../TEST_PLAN.md#独立进程启停验证)。

**思考题**　如果在启动失败的分支里直接 `return`，既不打印原文也不调用 `send`，会怎样？

**参考答案**　服务器收不到明确的失败信号。框架随后仍会抛出异常，当前测试使用的 Uvicorn 在强制启用生命周期时可能改走异常日志路径，再次打印堆栈。发送带固定说明的失败消息，才能让它按已知失败处理。

**可选练习**　把输入改为 `{"type": "lifespan.shutdown.failed", "message": "demo", "extra": 1}`，手写服务器收到的字典，检查是否还带有 `demo` 或 `extra`。

---

## 收到 200 后为什么正文还会中断

**P0.6-06-B · 后端 · HTTP 实测**　[TC-LOG-010](../../TEST_PLAN.md#http-输出验证)　｜　原第 21 课

你在 Vue 里请求一份列表。执行 `const response = await fetch(url)` 后，`response.ok` 是 `true`。接着执行 `await response.json()`，页面却进入了 `catch`。如果后端同事在日志里也看见 200，谁能证明列表传完了？

**先拆开两次等待**　浏览器拿到响应头，就能知道状态码。只有读完正文，才能知道这次传输有没有完成，还要检查内容能否解析成 JSON。即使是 200，传输中断或内容格式错误都可能让第二次等待失败。本课只看传输中断。Vue 场景是教学示例，下面的实测直接收发 HTTP 字节。

**看看后端实际送了什么**　[测试路由](../../../backend/tests/unit/test_uvicorn_http.py)先送出 200，再送出四个字节 `part`，准备生成下一块时抛了异常。客户端只拿到第一块，没有收到正常结束标记。假如我们看到 200 就打上“发送成功”，故障就被藏起来了。此时也不能再塞一份 500，前端正在等原来那份响应的下一段正文。

FastAPI 使用 ASGI 约定和 Uvicorn 交接数据。应用先交出一条 `http.response.start` 消息，里面有状态码和响应头。后面可以多次交出 `http.response.body` 消息。可以把它们想成不同种类的 JS 对象，靠 `type` 判断走哪条分支。它们留在服务端，浏览器拿到的是服务器转换后的 HTTP 字节。

[请求入口](../../../backend/app/main.py#L106-L107)把下面这个函数交给框架。每次收到一条消息，它都要转交给原来的 `send`。它还负责在响应头上写入请求编号，并在服务器记录访问日志的那一刻提供安全信息。正常结束时不返回业务数据。

**读源码**　[main.py · _TracedFastAPI.__call__ 内的 send_with_id](../../../backend/app/main.py#L92-L103)

```python
# 这个异步函数定义在请求入口内部，能用外层的 rid、scope 和 send，类似 JS 闭包。
        async def send_with_id(message: dict[str, Any]) -> None:
            # 响应头只在开始发送时写一次，后续正文可能分多次发送。
            # 方括号按键取值。只有开始消息进入这个分支，正文直接走下面的发送语句。
            if message["type"] == "http.response.start":
                # get 允许原消息没有 headers，这时用空列表。mutablecopy 得到可修改的头集合。
                headers = Headers(raw=message.get("headers", [])).mutablecopy()
                # 把入口已校验的请求编号写入响应，前端拿它向后端报告问题。
                headers["X-Request-Id"] = rid
                # ** 类似 JS 对象展开。复制原消息，再用更新过的原始字节对替换 headers。
                message = {**message, "headers": headers.raw}
                # Uvicorn 在发送响应头时记访问日志。只在这次调用里提供可信结果。
                # scope 是本次请求的信息。取框架匹配的路由模板，找不到就得到 None。
                route = getattr(scope.get("route"), "path", None)
                # with 临时绑定已筛选的模板和状态码。退出时恢复旧值，抛异常也会恢复。
                with response_context(route, message["status"]):
                    # await 等待服务器处理这一条开始消息。这里还没有发送后续的正文块。
                    await send(message)
                # return 让本次调用到此结束，防止下面再发送一次相同的响应头。
                return
            # 正文等其他消息照常转交，每次只等当前这一条，发送失败继续向上传播。
            await send(message)
```

**拿同一个请求做推演**　假设请求编号是 `req-stream`，先发 200，再发 `part`。测试路由没有登记为可打印模板，所以[临时上下文](../../../backend/app/core/logging.py#L356-L366)给出的路由名是 `unmatched`。看见 `http_response_started`，只能确定服务器开始处理响应头。

- **正常结束的推演**　如果生成器正常结束，服务器再发分块结束标记，客户端读取文本得到 `part`。这里要用 `response.text()` 理解，因为这四个字节本身就不构成 JSON。
- **实际中断**　生成下一块时抛错。应用记录 `api_response_interrupted`，它与开始记录共享请求编号和追踪编号。测试核对仅有一个 HTTP 状态行、一块正文，没有正常结束标记。之后再访问健康探针仍能收到 200。见[本轮实测](../../TEST_PLAN.md#http-输出验证)。

代价是需要按两个编号关联记录。普通日志可能丢失，没找到中断记录也无法证明浏览器收齐了内容。客户端要把读取正文这一步一起放进异常处理范围。

**思考题**　如果删掉分支里的 `return`，收到一条开始消息时会调用几次 `send`？这能解决正文中断吗？

**参考答案**　第一次发送成功后还会继续执行末尾的发送，总共尝试两次。服务器已经在等正文，重复发送响应头会违反消息顺序。要判断传输是否完成，应继续检查正文和结束标记。

**可选练习**　用纸写下“开始、第一块、下一块抛错”三个时刻，标出在哪个时刻能知道状态码，在哪个时刻才能确认这次中断。

## 变更记录

- 2026-12-28 · V1.1 · 图解启动信号与响应发送顺序。

- 2026-12-27 · V1.0 · 从原学习目录按模块整理，沿用原课的源码和验证记录。
