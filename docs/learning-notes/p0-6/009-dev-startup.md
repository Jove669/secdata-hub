# P0.6 开发准备 / 配置与开发启动

> 文档版本：V1.2
> 文档状态：部分实现
> 最后更新：2027-01-01
> 上级索引：[学习地图](../README.md)　｜　[开发计划 · P0.6-06-C](../../DEVELOPMENT_PLAN.md#p06-基线整改与开发准备)

从拼接数据库地址到检查 API 是否就绪，沿启动脚本看每一步的成功条件。这里的受控测试使用模拟的 Docker 命令，真实部署留到 P8 复验。

```mermaid
flowchart TD
    config["核对参数、配置与工具"] --> owner["核对资源归属，按需启动"]
    owner --> healthy["等待依赖容器健康"]
    healthy --> api["启动 API，检查 /readyz"]
    api -->|"状态码和正文都符合"| check["复核容器状态"]
    check -->|"通过"| done["脚本报告就绪"]
    api -->|"503 且仍有时间"| retry["等待后重试"]
    retry --> api
```

**按问题选读**　[密码里有特殊字符，连接地址怎么拼](009-dev-startup.md#密码里有特殊字符连接地址怎么拼) · [打印了版本号，为什么还是失败](009-dev-startup.md#打印了版本号为什么还是失败) · [怎样避免把 unhealthy 误判为 healthy](009-dev-startup.md#怎样避免把-unhealthy-误判为-healthy) · [收到 200，后端就准备好了吗](009-dev-startup.md#收到-200后端就准备好了吗) · [启动到一半按了 Ctrl+C，重来会怎样](009-dev-startup.md#启动到一半按了-ctrlc重来会怎样)

## 密码里有特殊字符，连接地址怎么拼

**P0.6-06-C · 部署 · 受控测试**　[TC-DEV-003](../../TEST_PLAN.md#开发凭证验证)　｜　原第 22 课

假设你在 MySQL 客户端里分别填了主机、用户名、密码和库名。换到 FastAPI 后，[init_engine](../../../backend/app/core/db.py#L27-L42) 接收一个配置对象，创建数据库引擎时却只给 SQLAlchemy 一个地址。谁把这几格合成了一个字符串？密码里本来就有 `@`，程序怎么知道主机从哪儿开始？

**先试最直观的写法**　沿用[本轮单测](../../../backend/tests/unit/test_dev_credentials.py#L26-L39)的合成数据。用户是 `reader`，密码是 `sample/app@:%`，主机是 `localhost`，端口是 `5432`，库名是 `example`。下面是手拼的教学反例，所有值都是虚构的。

```text
postgresql+asyncpg://reader:sample/app@:%@localhost:5432/example
```

人知道第二个 `@` 才是分界。SQLAlchemy 的地址解析函数 `make_url()` 读到第一个 `@` 就认为密码结束了。紧跟的冒号又表示端口开始。实际试了一下，它尝试把 `%@localhost:5432` 转为整数，抛出 `ValueError`。这时 PostgreSQL 还没接到请求，重置数据库密码解决不了解析问题。

**从 Vue 想起**　如果搜索词是 `A&B`，直接拼 `?q=A&B` 会把一个值拆开。你可以把原值交给 `URLSearchParams`，它知道哪个 `&` 属于数据。数据库地址也要区分数据与分隔符，但用户名、密码和主机各有位置，不能直接套查询参数的编码规则。

**读源码**　[config.py · Settings._application_database](../../../backend/app/core/config.py#L128-L138)。创建 `Settings` 时，Pydantic 会在各字段读完后调用这个校验方法。这里只看分项配置通过前面检查后的路径。`self` 是正在检查的配置对象，局部变量 `password` 已取出原始应用密码。初始化和迁移账号另行配置。

```python
# 以下是校验方法内部的分项配置分支，保留它在原文件中的缩进。
        # 传原始密码，让 SQLAlchemy 编码 @、/ 等字符。无配置时不再内置密码。
        # URL 是 SQLAlchemy 提供的类型。create 接收分开的字段，先得到一个地址对象。
        url = URL.create(
            # 第一个参数指定数据库和驱动。asyncpg 是 Python 与 PostgreSQL 通信的库。
            "postgresql+asyncpg",
            # 左边是参数名，右边从当前配置读值。这里用户名是 reader。
            username=self.app_db_user,
            # 两个 password 含义不同。左边指定密码字段，右边传入局部变量的原值。
            password=password,
            # 宿主机用 localhost。换到 Compose 的 backend 容器，主机要填服务名 postgres。
            host=self.app_db_host,
            # 端口直接传整数，无需自己拼冒号。
            port=5432,
            # 指定目标库 example。同一台服务器可以提供多个数据库。
            database=self.app_db_name,
        # 到这里调用结束。url 的每个字段都有自己的位置，还没有连接数据库。
        )
        # 引擎需要读到真实密码。False 让字符串保留可还原的密码，不能把它打印出来。
        self.database_url = url.render_as_string(hide_password=False)
        # 返回检查完成的配置对象。调用处从它的 database_url 属性取地址。
        return self
```

**再走一遍**　仍用上面那组数据。地址对象中的密码保留原值。转成字符串时，密码部分变为 `sample%2Fapp%40%3A%25`，其中 `%40` 表示密码里的 `@`。真正分隔主机的 `@` 仍留在外面。再用 `make_url()` 解析，端口得到整数 `5432`，密码恢复为最初的值。单测用 `assert` 要求解析后的五项和预期逐项相等，任一项不符就报失败。主机换成 `postgres` 也测了一次。

**调试时看什么**　编码可以还原，不能保密。别把地址发到聊天或日志里。只用合成数据，先检查地址能否解析、字段是否相等，再查连接。分项输入省去了手动转义，但要求你分清输入约定。这里的 `APP_DB_PASSWORD` 填原值，直接提供完整 URL 时要按 URL 规则编码。此次[受控验证](../../TEST_PLAN.md#开发凭证验证)没有连接真实数据库，无法证明这个角色能登录或拥有正确权限。

**思考题**　如果把原密码里的 `@` 手动换成 `%40`，再交给 `URL.create`，驱动最终拿到的是哪个值？

**参考答案**　它会把你输入的百分号也当作数据，字符串中这一段变成 `%2540`。解析一次后得到三个字符 `%40`，原来的单个 `@` 丢了。地址可以解析，密码却已经变了。

**可选练习**　只用上面的合成数据，想象把主机改成 `postgres`。先说出测试里哪一项预期要变，再看单测的 `host` 参数如何让同一段检查跑两次。

---

## 打印了版本号，为什么还是失败

**P0.6-06-C · 部署 · 受控测试**　[TC-DEV-001、002](../../TEST_PLAN.md#启动预检验证)　｜　原第 23 课

你准备在本机启动 PostgreSQL 和 Redis。启动前，[dev.sh](../../../scripts/dev.sh#L20-L38) 要确认两件事。电脑能找到 `docker` 这个命令吗？真正负责管理容器的后台程序能响应它吗？第一步就像确认电脑装了浏览器，第二步才是尝试访问服务。

**先看一次会误判的输出**　[测试替身](../../../backend/tests/dev_docker_stub.py)启动一个真实的 Python 子进程，模拟工具先打印 `27.0`，再报告错误并以 `19` 退出。子进程就是当前程序另外启动、可以等它结束的程序。这里的 19 是我们给测试选的数字，没有对应某个 Docker 故障。

如果只检查输出有没有内容，`27.0` 看起来很正常，脚本会继续往下走。问题在于一个程序可以边工作边输出，直到最后才知道成败。它结束时还会交出一个整数，叫**退出码**。按这组命令的约定，0 表示成功，其他数字表示失败。

在 Vue 里用 `fetch` 时，读到响应正文也要检查 `response.ok`。这个类比只用来区分“收到了内容”和“请求成功”。HTTP 用 2xx 表示成功，命令行这里看的是 0。

**读源码**　[check_dev_tools.py · probe](../../../scripts/check_dev_tools.py#L17-L27)。[main](../../../scripts/check_dev_tools.py#L72-L85) 把临时目录和查询版本的参数传给 `probe`。它负责启动命令、等待结束，成功时把去掉首尾空白的输出以字节串交给调用者。下面是决定能不能拿到结果的部分。

```python
# 以下保留函数内部的缩进。try 配合后面的 except 处理程序不存在或没有执行权限的情况。
    try:
        # subprocess 是 Python 自带的进程工具。run 启动子进程并等它结束，正常返回一个结果对象。
        result = subprocess.run(
            # *args 类似 JS 的 ...args。把 version 等参数逐个放进列表，不交给 shell 拼接解释。
            ["docker", *args],
            # cwd 指定子进程的工作目录。合成配置只放在这个临时目录中。
            cwd=directory,
            # env 是整理过的环境变量字典。保留 Docker 目标，排除会覆盖演练配置的变量。
            env=env,
            # 标准输入接到空设备。子进程读不到你的键盘输入。
            stdin=subprocess.DEVNULL,
            # 标准输出交给 Python 收集。成功后 result.stdout 中会有版本号等字节数据。
            stdout=subprocess.PIPE,
            # 标准错误可能带有本机路径等信息，直接丢弃。用户会看到脚本整理过的原因。
            stderr=subprocess.DEVNULL,
            # 单条命令最多等待 10 秒。超时会抛出 TimeoutExpired，另走超时处理。
            timeout=10,
            # 关键开关。退出码非零就抛出 CalledProcessError，本次赋值无法完成。
            check=True,
        )
```

**同一个版本号，走两次**

- **输出 27.0，退出 0**　成功对照中，`run` 返回结果对象。`probe` 用 `.strip()` 去掉首尾空白，把 `b"27.0"` 交给调用者。开头的 `b` 表示字节串。程序继续检查 Compose，也就是按配置管理多个容器的工具。测试让全部工具检查通过，但故意不放开发配置，最后按预期退出 4。
- **输出 27.0，退出 19**　`check=True` 使 Python 抛出异常。这种异常不由前面的文件错误分支处理，会传回 `main`。它保留 `status=19`，把故障归为工具不可用，脚本最终退出 3。测试还检查调用记录里只有第一步，原始错误没有出现在终端。

**调试时分两层看**　看到 `stage=tools` 和退出码 3，可以先核对 Docker 是否运行、目标是否正确。保留原始状态数值能帮助定位，丢弃原始错误也会减少细节。[本轮验证](../../TEST_PLAN.md#启动预检验证)用了受控命令，真实 Docker 兼容性仍待验。即使退出 0，输出内容也要单独检查，例如服务端版本不能为空。

**思考题**　如果删掉 `check=True`，不改其他代码，那个输出了 27.0、退出 19 的程序会让下一步执行吗？

**参考答案**　会。默认情况下 `run` 仍返回结果对象，19 存在 `result.returncode` 里。当前函数只取 `stdout`，调用者看到非空版本号就会继续检查 Compose。

**可选练习**　把成功对照改成“退出 0，版本号为空”，猜脚本会在哪里停。再看[测试中名为 empty 的用例](../../../backend/tests/unit/test_dev_preflight.py)，核对原因和调用次数。

---

## 怎样避免把 unhealthy 误判为 healthy

**P0.6-06-C · 部署 · 受控测试**　[TC-DEV-005、006](../../TEST_PLAN.md#容器健康验证)　｜　原第 24 课

你在开发电脑上启动 PostgreSQL 和 Redis。Docker 说容器已经启动，这时可以让后端连上去吗？想象刚运行 `npm run dev`，终端进程已经出现，页面却还在编译。数据库也可能需要先完成初始化。我们得分别知道进程是否运行、容器自己的检查是否通过。

**先看一次误报**　上版脚本把所有包含 `healthy` 的行过滤掉，剩下零行就提示健康。用 Vue 里熟悉的 JS 写出同一个判断，下面是教学反例。

```js
const checks = ['healthy', 'unhealthy']
const problems = checks.filter(value => !value.includes('healthy'))
console.log(problems.length) // 0
```

`includes` 判断的是一段文字是否出现过。Redis 的 `unhealthy` 包含这七个字母，于是异常被过滤了。还有一处容易漏掉。即使把判断改成严格相等，如果查询结果里只有一条健康的 PostgreSQL，过滤后也没有异常行。Redis 可能根本没出现在结果里。

**谁在调用**　[等待函数](../../../scripts/check_dev_health.py#L129-L150)查询 Docker，把输出和本次要求的服务名交给 `snapshot`。默认要求 `postgres` 和 `redis`。下面进入循环的后半段，每个 `row` 都是描述一个容器的 Python 字典，类似 JS 对象。函数前面已经排除了无关服务，检查项目名、容器名、重复项，并把服务名和容器编号存入 `containers`。每次查询都重新从空字典和 `waiting = False` 开始。

**读源码**　[check_dev_health.py · snapshot](../../../scripts/check_dev_health.py#L77-L89)

```python
# 注意缩进。前半段检查当前这条记录，后半段退回一层，检查整组记录。
        # 处于 starting 时仍要查完其他目标，不能让一个正在启动的服务掩盖另一个故障。
        # 字典的 get 按键取值，字段不存在就返回 None。!= 表示不等于。
        if row.get("State") != "running":
            # raise 抛出异常，停止本次检查。只交出固定原因和已核对过的服务名。
            raise HealthError("not_running", service)
        # 同一个容器还有 Health 字段，表示容器内部的健康检查结果。
        health = row.get("Health")
        # == 对比完整字符串。只有 starting 表示可以继续等。
        if health == "starting":
            # 记下需要重查。后面的服务即使健康，也不会把这个标记清掉。
            waiting = True
        # elif 类似 JS 的 else if。排除 starting 后，剩下只接受精确的 healthy。
        elif health != "healthy":
            # unhealthy、空字符串和缺失值都会在这里失败。
            raise HealthError("not_healthy", service)

    # 遍历本次要求的服务名，主动寻找漏掉的服务。
    for service in targets:
        # 对字典使用 not in 查的是键，也就是服务名。
        if service not in containers:
            # 比如只查到 postgres，就在这里报告缺少 redis。
            raise HealthError("missing_service", service)
    # 返回一个二元组。调用者分别接收容器编号字典和是否需要继续等待的布尔值。
    return containers, waiting
```

**跟一次真实测试里的顺序**　[成功用例](../../../backend/tests/unit/test_dev_health.py#L157-L162)让 PostgreSQL 先健康，Redis 仍是 `running + starting`。第一次查齐两个服务，返回的等待标记是 `True`。模拟时钟走过 2 秒，第二次两项都健康，返回 `False`。脚本立即再查一次，确认容器编号没变且仍然健康，才报告通过。

**再走一次失败路径**　还是这两项，第二次让 Redis 返回 `running + unhealthy`。它跳过 `starting` 分支，进入 `elif`，抛出异常。脚本报告 `service=redis reason=not_healthy`，退出码是 6。若第二次连 Redis 那行都没有，则是 `missing_service`。这两个原因能帮助你区分“查到了但异常”和“没查到”。

代价是成功前要多查一次。即使两次都通过，也不能保证下一刻不会故障，更不能证明应用密码正确。[本轮测试](../../TEST_PLAN.md#容器健康验证)使用模拟状态，真实 Docker 和 API 就绪仍需单独验证。

**思考题**　第一条记录是 Redis 正在启动，第二条是 PostgreSQL 已退出。如果把 `waiting = True` 换成直接返回“请等待”，会发生什么？

**参考答案**　函数会提前结束，第二条记录根本没被检查。脚本会反复等待，掩盖 PostgreSQL 已退出的故障。保留标记并继续检查，才能在同一轮立即停止。

**可选练习**　把两条记录的顺序颠倒，分别写下谁先触发异常，以及最终的退出码。

---

## 收到 200，后端就准备好了吗

**P0.6-06-C · 部署 · 受控测试**　[TC-DEV-004、007、008](../../TEST_PLAN.md#分阶段启动验证)　｜　原第 25 课

你打开 Vue 管理台，页面能加载，第一次请求用户列表却失败了。假设后端进程已经运行，但它连接 PostgreSQL 时密码不对。即使[容器健康检查](009-dev-startup.md#怎样避免把-unhealthy-误判为-healthy)通过了，也不能回答“这个后端现在能用自己的账号访问数据库吗”。

这就是 [FastAPI 的 /readyz](../../../backend/app/api/health.py#L33-L49) 要回答的问题。它让应用自己检查 PostgreSQL 和 Redis。今天只学一件事，**把 HTTP 状态码和响应正文放在一起判断**。

**从熟悉的写法出发**　假如你在 Vue 里写 `if (response.ok) showReady()`，收到 200 就会亮绿灯。现在假设有个程序连错了接口，拿到的是存活探针 `/healthz` 的 200。它只说明进程能回答请求，连查询数据库的动作都没做。再看下面这组教学数据。

```json
{
  "status": "not_ready",
  "dependencies": {
    "postgres": {"ok": false, "detail": "unavailable"},
    "redis": {"ok": true, "detail": "ok"}
  }
}
```

按项目约定，这份正文应该配 503。若配上 200，说明返回结果自相矛盾，此时继续等待可能掩盖接口错误。测试特意构造了这组错误组合。

**谁在判断**　运行 `dev.sh --with-api` 时，脚本先检查容器，再在本次后端容器内调用 [probe](../../../scripts/probe_dev_ready.py#L39-L62)。它请求 `/readyz`，把 HTTP 状态码和正文交给 `classify`。下方代码开始前，程序已经把 JSON 解成 Python 字典，并确认恰好有两项依赖。`status` 是 HTTP 数字，`payload["status"]` 是正文里的字符串，`checks` 就是上面的 `dependencies`。

**读源码**　[probe_dev_ready.py · classify](../../../scripts/probe_dev_ready.py#L22-L36)

```python
# 下面保留函数内缩进。values() 类似 Object.values(checks)，依次取两个依赖的检查结果。
    for item in checks.values():
        # 先验证它是字典，再用 set 取全部键名。多一个或少一个字段都不接受。
        if not isinstance(item, dict) or set(item) != {"ok", "detail"}:
            # raise 中止当前函数，交给调用方报告格式错误。
            raise ValueError
        # Python 中 1 == True。契约只接受 JSON 布尔值，不能用普通真值判断代替。
        # type 取实际类型。is not bool 会拒绝数字 1 和字符串 "true"。
        if type(item["ok"]) is not bool:
            raise ValueError
        # Python 的条件表达式，类似 JS 的 item.ok ? 'ok' : 'unavailable'。
        expected = "ok" if item["ok"] else "unavailable"
        # 检查 ok 和 detail 是否互相吻合，避免一项同时报告成功和失败。
        if item["detail"] != expected:
            raise ValueError
    # 退出循环后汇总。all 类似数组的 every，两项都为真才会得到 True。
    ready = all(item["ok"] for item in checks.values())
    # 三个条件必须同时成立。HTTP 成功、正文称已就绪、两项检查也都成功。
    if status == 200 and payload["status"] == "ready" and ready:
        # 返回给外层脚本，外层还要复核容器状态。
        return "ready"
    # 503 和正文都明确说没准备好，而且确实有依赖失败，才允许稍后再试。
    if status == 503 and payload["status"] == "not_ready" and not ready:
        return "retry"
    # 其他组合互相矛盾，按错误处理，不能一直等。
    raise ValueError
```

**跟着上面的数据走一遍**

1. PostgreSQL 返回 `false`，说明是 `unavailable`，两者一致。Redis 也通过格式检查。汇总后 `ready` 为 `False`。
2. **可以恢复**　HTTP 为 503 时返回 `retry`。脚本最多等 2 秒再检查。假设下一次 PostgreSQL 恢复，结果变成 `true` 和 `ok`，整体状态变为 `ready`、HTTP 变为 200。此时返回 `ready`，外层复核容器通过后才提示成功。
3. **应当停止**　保持原始正文，只把第一次的 HTTP 改成 200。两个分支都不满足，抛出异常。脚本报告 `invalid_response`，返回 6。即使是合法的 503 也不能无限等，阶段时间耗尽会返回 7。

代价是接口若要增加字段，探测程序也得跟着更新。容器内检查还不能证明浏览器经过 Vite 代理能访问服务。[本轮测试](../../TEST_PLAN.md#分阶段启动验证)用进程内 FastAPI 响应和受控命令验证判断逻辑，真实部署另验。

**思考题**　如果 PostgreSQL 和 Redis 都返回 `true`，正文写着 `ready`，HTTP 却是 503，程序会等待重试吗？

**参考答案**　不会。两项都正常，`not ready` 为假，正文也没有声明 `not_ready`。这组结果违反接口约定，应该先查为什么状态码和正文不一致。

**可选练习**　只把示例中的 `false` 改成数字 `0`，沿代码找出最先拒绝它的判断。

---

## 启动到一半按了 Ctrl+C，重来会怎样

**P0.6-06-C · 部署 · 受控测试**　[TC-DEV-009、010](../../TEST_PLAN.md#资源与中断验证)　｜　原第 26 课

**这节课只学一件事**　看懂脚本怎样判断重试时还需要启动谁。读完后，给你一份容器状态，你应该能猜出下一条命令，以及什么情况下根本不该执行它。

你在 Vue 里点了“提交”，等了几秒关掉页面。重新打开时，你会先查订单是否已经创建。因为浏览器没等到响应，服务器也可能已经把订单写进 MySQL。开发启动也有这个问题。你按 Ctrl+C 结束了眼前的脚本，负责创建容器的 Docker 后台程序可能已经完成了一部分工作。两者相似之处是都得重新查状态。这里判断的是本机容器，不能把这段代码拿去保证订单不会重复扣款。

**先认清三个东西**　镜像像打包好的程序。容器是按镜像创建的一个实例，创建完成后可以还没运行。数据卷是单独保存文件的地方，例如 PostgreSQL 的数据目录。即使关掉容器，卷仍可能保留。重试时删除旧卷，可能把你已经录入的记录一起删掉。

**把问题缩小到两个服务**　你在仓库根目录运行 `./scripts/dev.sh`。[入口](../../../scripts/dev.sh)调用 `start(False)`，表示只要求 PostgreSQL 和 Redis。两只容器都已创建，PostgreSQL 刚启动，你就按了 Ctrl+C。第一次脚本返回 130。第二次运行时，脚本重新查询 Docker。下面是[中断重试用例](../../../backend/tests/unit/test_dev_resources.py)中 `start` 这一组数据的简写，真实 ID 长 64 位。

```python
# 教学示例。括号里依次是容器 ID 和状态。
services = ("postgres", "redis")
known = {"postgres": ("A", "running"), "redis": ("C", "created")}
```

**直觉会在哪儿出错**　如果写成“两个名字都存在，直接等健康”，C 虽然存在，里面的 Redis 却还没运行，等多久也不行。如果一律按名字启动，检查完后名叫 `secdata-redis` 的容器被换成了别的实例 D，命令就可能发给 D。程序需要先确认归属，再针对核准的那个实例补启动。

**谁准备了输入**　[资源检查器](../../../scripts/check_dev_resources.py)查工作区标签、配置、卷、网络和端口。比如它发现另一个容器也在用 Redis 的卷，就返回冲突，外层退出 8。下面这段根本不会运行。检查通过后，缺失的容器先创建再检查，因此这一段可以直接按名字查 `known`。

**读源码**　[start_dev.py · start](../../../scripts/start_dev.py#L137-L146)。输入是本阶段的服务名、已核准状态及截止时间。它负责补启动和核对健康，全部阶段通过后外层才返回 0。

```python
            # 标出正在启动服务。若端口此时被占，错误输出会带上 stage=start。
            stage = "start"
            # 和 JS 的 for (const name of services) 类似，先取 "postgres"，再取 "redis"。
            for name in services:
                # 字典按名字查值。逗号把一对值拆开，类似 JS 的 const [identity, state] = known[name]。
                # 第一次拿到 A 和 running。若名字缺失，Python 会抛 KeyError，不会返回 undefined。
                identity, state = known[name]
                # != 表示不相等。上游只放行 running、created、exited，所以这里仅补启动后两种。
                if state != "running":
                    # 传给 control 两个参数。第一个是命令参数组成的元组，第二个是本阶段截止时刻。
                    # 它等待命令完成，成功返回 None。非零退出或超时会抛异常，下一行就不会执行。
                    control(("docker", "start", identity), deadline)
                    # 更新本次脚本的内存记录，ID 仍是 C。这里没有写数据库，也没有证明 Redis 能用了。
                    known[name] = (identity, "running")
            # 缩进退回到 for 外，两个服务处理完才执行一次。出错时用 stage 说明当前检查到哪一步。
            stage = "health"
            # Python 条件表达式。依赖阶段取两个名字，后端阶段则把依赖和 backend 一起复查。
            active = targets if backend else DEPENDENCIES
            # 字典推导式为每个服务取第 0 项，也就是 ID。结果是 {"postgres": "A", "redis": "C"}。
            expected = {name: known[name][0] for name in active}
            # 把目标、原截止时刻和预期 ID 交给等待函数。它成功返回核实过的 ID 字典，失败抛异常。
            # 这里无需保存返回值，只有函数正常结束，外层才能继续。
            wait_healthy(active, deadline, expected)
```

**跟着同一份数据走两遍**

1. **正常恢复**　A 已运行，跳过启动。C 是 `created`，只发一次 `docker start C`。随后即使两者都在运行，也要查健康值。如果 C 还在初始化，脚本在原预算内等一会儿再查。两项都健康，复核仍是 A 和 C，默认模式才返回 0。测试检查第二次运行只有一条启动记录 `start redis`，没有再次拉取或创建。
2. **启动失败**　仍从 A 运行、C 已创建开始。假设刚检查完端口，另一个程序占用了 6379。Docker 报告端口冲突，`control` 抛出异常。内存里的 C 还没改成 `running`，也没进入健康等待。外层返回 8，保留 A 和 C。这是用同一份数据做的推演，测试里另用 `late` 场景验证了首个启动命令遇到端口冲突时会停止。

**代价和边界**　重查需要多跑几条命令，仍然不能阻止别人同时操作 Docker。完整 ID 能避免按旧名字启动新实例，不能保证服务一直健康。这里的[实测记录](../../TEST_PLAN.md#资源与中断验证)使用了模拟的 Docker，真实卷中的数据能否完整保留还要在隔离环境复验。

**思考题**　假如 Redis 的启动命令已经成功，脚本却在改写 `known` 之前被中断。再运行一次，还会发 `docker start C` 吗？

**参考答案**　取决于重查结果。若 C 已运行且归属匹配，就跳过启动，继续核对健康。若它已经退出，核实通过后才补启动。若卷被别人占用，就停止。上一次 Python 进程里的字典已经消失。

**可选练习**　把示例里 A 的状态改成 `exited`，C 改成 `running`，在纸上写出唯一的启动命令，再写出仍要检查健康的两个服务名。

**第 67 轮补充**　[认证来源验证](../../TEST_PLAN.md#请求来源与双提交验证)也要比较配置文件与 Compose 实际交付值。只看文件会漏掉宿主同名变量覆盖。

## 变更记录

- 2027-01-01 · V1.2 · 更新数据库连接配置的源码定位，补充认证来源预检。

- 2026-12-28 · V1.1 · 图解带 API 的启动检查顺序。

- 2026-12-27 · V1.0 · 从原学习目录按模块整理，沿用原课的源码和验证记录。
