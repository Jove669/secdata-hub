# P0.6 开发准备 / 表单校验与错误响应

> 文档版本：V1.1
> 文档状态：部分实现
> 最后更新：2026-12-28
> 上级索引：[学习地图](../README.md)　｜　[开发计划 · P0.6-06-B](../../DEVELOPMENT_PLAN.md#p06-基线整改与开发准备)

假设 Vue 表单提交失败。看后端怎样把异常变成页面能用的提示，以及生成字段提示失败时如何保留原来的状态码。这里使用测试路由。

```mermaid
flowchart TD
    form["Vue 提交表单"] --> bad["测试路由校验失败"]
    bad --> safe{"能安全生成字段提示？"}
    safe -->|"能"| detail["附上允许显示的字段提示"]
    safe -->|"不能"| fallback["省略字段提示"]
    detail --> resp["页面仍收到 400 和请求编号"]
    fallback --> resp
```

**按问题选读**　[Vue 收到的错误是怎么生成的](007-api-errors.md#vue-收到的错误是怎么生成的) · [字段提示生成失败时还能保住 400 吗](007-api-errors.md#字段提示生成失败时还能保住-400-吗)

## Vue 收到的错误是怎么生成的

**P0.6-06-B · 后端 · 进程内测试**　[TC-LOG-005](../../TEST_PLAN.md#管理接口错误验证)　｜　原第 17 课

Vue 列表把页码传成了 `abc`。你想提示用户改页码，又想让同事能定位这次请求。FastAPI 的 [validation_error](../../../backend/app/api/errors.py#L67) 已判断输入有误，把 400、错误码和安全文案交给下面的函数。它只负责把这些值和本次请求编号装成 HTTP 响应。

如果直接返回一个带 `error` 的普通字典，路由可能仍以 200 结束。Axios 默认会走成功分支，页面接着读列表，反而报“找不到数据”。反过来，只发 400，页面也不知道该显示什么。试着把状态码和正文分开看。

**读源码**　[api/errors.py · _error_response](../../../backend/app/api/errors.py#L25-L39)

```python
# def 定义函数。status 是整数状态码，code 和 message 分别是错误码和安全文案。
# * 后面的 details 只能按名称传入，可传一组字典，默认 None 表示没有详情。
# -> JSONResponse 说明返回的是响应对象，FastAPI 随后把它发给浏览器。
def _error_response(
    status: int, code: str, message: str, *, details: list[dict[str, str]] | None = None
) -> JSONResponse:
    # 只从入口已校验的上下文取编号。原始异常可能包含密码、请求体和内部路径。
    # 新建字典，键是字符串，值可有不同类型。先只放程序用的 code 和给人看的 message。
    error: dict[str, Any] = {"code": code, "message": message}
    # None 和空列表在这里都算假，前端可以靠键是否存在判断有没有提示。
    if details:
        # 只装入调用方已经筛过的详情。这个函数自己不会清洗原文。
        error["details"] = details
    # 创建并返回响应。类似 JS 的 new Response，这里会把字典编码为 JSON。
    return JSONResponse(
        # status_code 写到 HTTP 状态里，Axios 在 response.status 读取。
        status_code=status,
        # 说明正文格式和中文编码。
        media_type="application/json; charset=utf-8",
        # content 接受整个正文字典，对应 Axios 的 response.data。
        content={
            # 把刚才的错误字典放在 error 下。
            "error": error,
            # get() 读取当前请求的编号，和响应头里的编号一致。
            "meta": {"requestId": request_id_ctx.get()},
        },
    )
```

**跟一次请求**　[测试路由](../../../backend/tests/unit/test_api_errors.py)要求 `page` 为整数。给它合法请求体和 `page=1`，校验通过就不会走这里。换成 `page=abc`，请求编号用 `req-demo-40`，返回 400。下面是前端教学示例，假设 Axios 使用默认状态判断。

```js
// 仅演示 catch 内的读取。断网时可能没有 response，?. 会让判断停下来。
const response = err.response
if (response?.status === 400 && response.data.error.code === 'VALIDATION_ERROR') {
  // 客服或开发者可以用这个编号排查，不必索要用户提交的原文。
  console.log(response.data.meta.requestId)
}
```

控制台会得到 `req-demo-40`。页面能看到“请求参数不符合要求”，看不到 `abc`。代价是用户有时只能得到通用提示。若后端返回的内容违反了自己声明的模型，[实测](../../TEST_PLAN.md#管理接口错误验证)得到 500 和 `INTERNAL_ERROR`，输入正确的用户也可能遇到它。

**思考题**　页面收到 500 时，为什么不能一律提示“请修改页码”？

**参考答案**　500 说明服务端处理失败。改页码未必有用，应该保留请求编号，方便检查服务端。

**可选练习**　假设网络断开，预测示例里哪一步会停止。

---

## 字段提示生成失败时还能保住 400 吗

**P0.6-06-B · 后端 · 进程内测试**　[TC-LOG-007](../../TEST_PLAN.md#过滤失败验证)　｜　原第 18 课

Vue 的设备表单希望把提示标到出错的输入框。用项目的[临时测试路由](../../../backend/tests/unit/test_api_errors.py)演示，正式设备接口尚未实现。FastAPI 把一次请求的校验异常 `exc` 交给处理器。管理接口此时已经确定要返回 400，只剩下“能不能指出哪个字段错了”。

最直接的写法是把校验器给的第一条错误发回页面。它可能包含用户输入，还可能在读取错误列表时再次抛错，让 400 变成 500。这里像在 JS 中给一个可选步骤单独加 `try...catch`。允许公开的字段由后端决定，前端隐藏文字挡不住人查看网络响应。

**读源码**　[api/errors.py · validation_error](../../../backend/app/api/errors.py#L70-L82)

```python
    # try 只保护识别详情的步骤，避免把其他业务异常误当成参数错误。
    try:
        # 传入异常对象。辅助函数读位置和类型，只有请求体顶层 deviceType 的枚举取值错误才返回 True。
        known = _has_device_type_error(exc)
    # 读取失败就走这里，捕获普通异常。异步任务的取消信号仍可向外传递。
    except Exception:
        # 请求已判定为 400。可选详情出错时仍返回通用说明，不重试或回传原异常。
        # 和不认识的字段一样，标记为不能提供详情，继续往下走。
        known = False
    # known 为 True 才能走带字段名的分支。
    if known:
        # 调用构造错误响应的函数。return 表示构造好响应就结束本次处理。
        return _error_response(
            # 状态仍为 400，便于客户端区分请求问题与服务问题。
            400,
            # 给程序固定的判断值。
            "VALIDATION_ERROR",
            # 给人固定文案，不拼接收到的具体值。
            "字段 deviceType 取值不在允许范围",
            # 按名称传 details。方括号里只有一项，字段与原因都来自固定约定。
            details=[{"field": "deviceType", "reason": "not_in_enum"}],
        )
    # 没有命中或识别失败时走到这里，省去 details，编号仍由响应函数补上。
    return _error_response(400, "VALIDATION_ERROR", "请求参数不符合要求")
```

**同一份输入，两条路径**　表单发来 `{"deviceType":"demo"}`，编号是 `req-detail`。测试模型只允许 `firewall` 或 `waf`。正常识别时，`known=True`，页面能把 `not_in_enum` 对应到设备类型输入框。若读取错误列表时抛错，`known=False`，页面只显示“请求参数不符合要求”。两次都是 400、`VALIDATION_ERROR`、`req-detail`，都不复制原值。

[故障测试](../../TEST_PLAN.md#过滤失败验证)还验证了故障解除后，下一次请求又能得到详情。代价是新字段要先登记，页面才能收到它的具体提示。

**思考题**　把同名字段放进查询参数，为什么不给设备类型输入框标红？

**参考答案**　请求体字段和查询参数可以同名。这里只确认过请求体顶层字段的含义，不能凭名字把另一个位置的错误指给它。

**可选练习**　把请求体改成空对象，预测是否会出现 not_in_enum。缺少字段和取值错误是两种原因。

## 变更记录

- 2026-12-28 · V1.1 · 图解校验失败时的响应路径。

- 2026-12-27 · V1.0 · 从原学习目录按模块整理，沿用原课的源码和验证记录。
