# P0.6 开发准备 / API 健康检查与请求追踪

> 文档版本：V1.1
> 文档状态：部分实现
> 最后更新：2026-12-28
> 上级索引：[学习地图](../README.md)　｜　[开发计划 · P0.6-06-B](../../DEVELOPMENT_PLAN.md#p06-基线整改与开发准备)

从 Vue 发出的请求往回查。先判断服务能否接单，再用响应头里的编号找到同一次请求的日志。

```mermaid
flowchart TD
    req["按排查目的选择一个接口"] --> live["/healthz · 应用能回话吗"]
    req --> ready["/readyz · 数据库和 Redis 能用吗"]
    live --> response["响应头返回请求编号"]
    ready --> response
    response --> trace["用编号查这次请求的运行日志"]
```

**按问题选读**　[为什么有两个健康检查接口](005-request-tracing.md#为什么有两个健康检查接口) · [前端怎么拿到一次请求的编号](005-request-tracing.md#前端怎么拿到一次请求的编号) · [两个请求怎么分清彼此](005-request-tracing.md#两个请求怎么分清彼此)

## 为什么有两个健康检查接口

**P0.6-06-B · 后端 · 进程内测试**　[TC-LOG-006](../../TEST_PLAN.md#就绪探针单元验证)　｜　原第 12 课

FastAPI 启动后，Vue 可以请求两个根路径。启动工具用它们回答不同的问题。`GET /healthz` 问“应用还能回话吗”，`GET /readyz` 问“依赖都能用了吗”。这种用请求检查服务状态的接口叫探针，前面不用加 `/api/v1`。

假如只看进程有没有启动，数据库断开时仍可能把服务当成就绪。反过来，把一次数据库故障当成进程死亡，重启应用也未必解决问题。就绪处理器接收 FastAPI 提供的响应对象，检查两个依赖，返回状态字典，必要时还要改 HTTP 状态。

**读源码**　[api/health.py · readyz](../../../backend/app/api/health.py#L35-L49)

```python
# 这是 readyz 的函数体。参数 response 由 FastAPI 提供，可以改写 HTTP 状态码。
    # 公开响应只根据检查结果生成，不能透传驱动或内部诊断文本。
    # 等 PostgreSQL 检查执行 SELECT 1。结果有两项，只保留布尔值，_ 表示这里不用诊断文字。
    db_ok, _ = await check_database()
    # 再等待 Redis 对 PING 的答复。两个 await 按顺序执行，和连续写两个 JS await 类似。
    redis_ok, _ = await check_redis()

    # 两个值都是布尔值。and 要求两者都真，才算就绪。
    ready = db_ok and redis_ok
    # not 把条件反过来，任一依赖失败就进入下面的分支。
    if not ready:
        # 把响应状态改成 503。都成功时保留默认 200。
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    # 把下面的 Python 字典返回给 FastAPI，由框架转成 JSON。
    return {
        # Python 的条件表达式先写成立时的值，对应 JS 的 ready ? 'ready' : 'not_ready'。
        "status": "ready" if ready else "not_ready",
        # 单独列各依赖，方便定位是哪一项失败。
        "dependencies": {
            # 保留 PostgreSQL 的真假值和固定文字，避免把连接串带回浏览器。
            "postgres": {"ok": db_ok, "detail": "ok" if db_ok else "unavailable"},
            # Redis 同样只使用固定文字，不拼接驱动报错。
            "redis": {"ok": redis_ok, "detail": "ok" if redis_ok else "unavailable"},
        # 结束内层依赖字典。
        },
    # 结束最外层响应字典。
    }
```

**从正常到断线**　两项都真时，两个探针都返回 200。把数据库改为假，Redis 保持真，健康探针仍是 200，就绪探针变为 503、`not_ready`，两项详情分别为 `unavailable` 和 `ok`。代价是每次就绪检查都要访问依赖。接口只报告当时的状态，是否继续等待由调用方决定。见[合成故障验证](../../TEST_PLAN.md#就绪探针单元验证)。

**思考题**　数据库断开后，为什么还能收到后端返回的 503？

**参考答案**　FastAPI 自己还在运行，所以可以告诉调用方依赖有故障。如果 FastAPI 也停止了，直连时可能连 HTTP 响应都收不到。

**可选练习**　只让 Redis 出故障，预测 `/readyz` 的结果。答案是 503，PostgreSQL 的详情为 `ok`，Redis 为 `unavailable`。

---

## 前端怎么拿到一次请求的编号

**P0.6-06-B · 后端 · 进程内测试**　[TC-LOG-003](../../TEST_PLAN.md#请求编号验证)　｜　原第 13 课

在 Vue 中同时刷新两次列表，一次失败、一次成功。只说“刚才报错”很难找到是哪次请求。后端给每次响应带上 `X-Request-Id`。下面是 Axios 教学示例，假设已经配置好后端地址。

```js
// 请求头里的编号只是建议。真正用于排查的是服务端在响应头里返回的值。
const response = await axios.get('/healthz', {
  headers: { 'X-Request-Id': 'req-vue-36' }
})
console.log(response.headers['x-request-id'])
```

如果照抄客户端发来的值，有人可能在头里放入不合规文本，也可能给出两个互相冲突的值。[后端入口](../../../backend/app/main.py#L90-L107)先调用下面的函数，把请求对象变成一个确定的字符串，再交给 `send_with_id` 写进响应头。

**读源码**　[main.py · _resolve_request_id](../../../backend/app/main.py#L37-L48)

```python
# def 定义函数。request 是传入对象，箭头后的 str 表示返回字符串。
def _resolve_request_id(request: Request) -> str:
    """只接受单一合法值。重复、超长和格式错误一律整体替换。"""
    # getlist 保留同名头的全部值，才能识别重复头。
    values = request.headers.getlist("X-Request-Id")
    # and 先判断只有一项，成立后才取下标 0 做格式与长度检查，避免访问空列表。
    if len(values) == 1 and valid_request_id(values[0]):
        # 合法就提前返回。接下来只处理缺失、重复或不合法的情况。
        return values[0]

    # uuid4 创建随机编号，str 把它变成可以放进请求头的文字。
    rid = str(uuid.uuid4())
    # 原地更新，让当前请求缓存的 Headers 与下游路由都只看到新编号。
    # 请求头视图本身只读，先做一份可修改的副本。
    headers = request.headers.mutablecopy()
    # 用确定的单值替换这一项。
    headers["X-Request-Id"] = rid
    # [:] 对原列表整体替换内容，保留列表身份，让已经持有它的代码也读到新值。
    request.scope["headers"][:] = headers.raw
    # 返回同一个新编号，供上下文和响应头使用。
    return rid
```

**对照两次请求**　发一次 `req-vue-36`，示例能读回同一个值。发两个相同的头，数量为 2，也会换成一个新 UUID。像 Axios 拦截器一样，这里统一处理所有请求，但代码在服务端，连后续分段发送响应的时机也要考虑。合法值仍可能重复，不能用来认证。见[请求编号验证](../../TEST_PLAN.md#请求编号验证)。

**思考题**　前端发出 `req-vue/36`，排查问题时应该提供哪个编号？

**参考答案**　提供响应头里的新 UUID。斜杠不符合约定，后端已经换了编号。即使格式正确，客户端也能重复使用一个值，所以不能凭它确认用户身份。

**可选练习**　把示例里的请求头删掉，预测连续请求两次的结果。两次都应得到编号，且编号不同。

---

## 两个请求怎么分清彼此

**P0.6-06-B · 后端 · 进程内测试**　[TC-LOG-004](../../TEST_PLAN.md#请求追踪隔离验证)　｜　原第 14 课

Vue 同时发出 A、B 两个请求，碰巧都用了 `req-first`。A 在等数据库，B 开始执行。如果把编号放到像 Pinia 那样的共享变量里，B 会覆盖 A 的值，A 恢复执行时就把日志写到了 B 名下。

[HTTP 入口](../../../backend/app/main.py#L105-L107)用 `with trace_context(rid)` 包住处理和发送。传入外部请求编号，内部生成独立追踪编号。两个值保存在 ContextVar 中，可以把它理解成当前异步任务能读取的局部状态。它不会驱动页面更新，这个函数也不需要把编号逐层返回给调用方。

**读源码**　[core/logging.py · trace_context](../../../backend/app/core/logging.py#L28-L39)

```python
# 这个装饰器把带 yield 的函数变成可以放在 with 后面的上下文管理器。
@contextmanager
# 参数可以是字符串或 None，省略时为 None。Iterator[None] 描述下面让出一次执行权时不传出值。
def trace_context(request_id: str | None = None) -> Iterator[None]:
    """请求传入已校验编号。独立后台工作不传编号，另起一次追踪。"""
    # uuid4 每次生成新的随机编号，str 把它转成文字。
    trace_id = str(uuid.uuid4())
    # set 返回用于恢复旧值的 token。嵌套调用退出时，直接设为 None 会丢掉外层编号。
    # set 写入当前请求编号，返回一张用于恢复旧值的凭据。这里的 token 与登录令牌无关。
    request_token = request_id_ctx.set(request_id)
    # 追踪编号也单独保存恢复凭据，两者不能混用。
    trace_token = trace_id_ctx.set(trace_id)
    # 接下来的请求可能失败，所以先为退出时的清理做准备。
    try:
        # 暂停这个函数，让 with 内的请求处理代码执行，期间可以多次 await。
        yield
    # 请求完成、抛错或取消后，都会回到 finally。
    finally:
        # 用追踪变量自己的凭据恢复进入前的值。
        trace_id_ctx.reset(trace_token)
        # 再恢复外部请求编号，嵌套使用时不会丢掉外层状态。
        request_id_ctx.reset(request_token)
```

**模拟交错**　把实际 UUID 简写成 T1 和 T2。A 记下 `(req-first,T1)`，等待期间 B 记下 `(req-first,T2)`，A 继续时仍读到 T1，B 结束前仍读到 T2。改成共享变量，A 就可能读到 T2。[并发测试](../../TEST_PLAN.md#请求追踪隔离验证)还核对了退出和中断恢复。

边界在创建新任务时。新任务默认复制创建时的上下文，独立后台工作仍需显式隔离，不能指望外层退出帮已经创建的任务清空状态。

**思考题**　如果里面的任务结束时直接把两个值都设成 None，外层请求还有日志要写，会怎样？

**参考答案**　外层会丢掉原编号。reset 用的是进入时保存的凭据，原来是什么就恢复成什么。

**可选练习**　把 B 改为 req-second，写出四条记录的两列编号，再对照[并发用例](../../../backend/tests/unit/test_trace_context.py)里的 pair。

## 变更记录

- 2026-12-28 · V1.1 · 图解健康检查和请求追踪。

- 2026-12-27 · V1.0 · 从原学习目录按模块整理，沿用原课的源码和验证记录。
