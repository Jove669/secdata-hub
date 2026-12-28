# P0.6 开发准备 / 测试环境与数据库连接

> 文档版本：V1.1
> 文档状态：部分实现
> 最后更新：2026-12-28
> 上级索引：[学习地图](../README.md)　｜　[开发计划 · P0.6-06-A](../../DEVELOPMENT_PLAN.md#p06-基线整改与开发准备)

跑集成测试之前，先确认配置指向专用测试库。连接池重新取连接时，还得确认这次真正连到了谁。

```mermaid
flowchart TD
    cfg["启用集成测试"] --> target{"测试目标与登记一致？"}
    target -->|"否"| stop["连接前停止"]
    target -->|"是"| pool["从连接池取 PostgreSQL 连接"]
    pool --> identity{"实际库和角色符合要求？"}
    identity -->|"否"| block["拒绝使用这条连接"]
    identity -->|"是"| test["才执行探活"]
```

**按问题选读**　[测试怎么知道自己连的是哪个库](001-test-targets.md#测试怎么知道自己连的是哪个库) · [连接池重新取连接时为什么还要检查身份](001-test-targets.md#连接池重新取连接时为什么还要检查身份)

## 测试怎么知道自己连的是哪个库

**P0.6-06-A · 测试 · 单元测试**　[TC-DB-001](../../TEST_PLAN.md#81-后端pytest)　｜　原第 1 课

你在 Vue 里切换过开发和生产的接口地址。如果测试忘填专用地址，程序沿用默认配置，看到“连接成功”也可能测错库。

打开[三个探活测试](../../../backend/tests/integration/test_dependencies.py)会看到参数 `probe_settings`。这是 Pytest 的夹具，即测试开始前按名字调用的准备函数。它接收命令行配置，用登记文件和本次运行清单核对 PostgreSQL 与 Redis。通过才交出测试配置，未启用集成测试则跳过。下面看已启用的分支。

**读源码**　[tests/conftest.py · probe_settings](../../../backend/tests/conftest.py#L73-L83)

```python
    # 先准备空列表，稍后按约定顺序装两个文件路径。
    paths = []
    # 依次检查登记文件、运行清单。少任何一个都不能去连服务。
    for option in ("--probe-registry", "--probe-run"):
        # 取出该选项收到的值。没有值就用空列表，类似 JS 的 values || []。
        values = pytestconfig.getoption(option) or []
        # 再取本次调用的原始参数，避免把配置文件里悄悄补的值当成用户选择。
        args = pytestconfig.invocation_params.args
        # len 要等于 1。any 检查至少有一项显式传入，split 只按第一个等号切开，取选项名。
        if len(values) != 1 or not any(arg.split("=", 1)[0] == option for arg in args):
            # pytest.fail 立即结束测试并标记失败。f 字符串只写选项名，不打印连接配置。
            pytest.fail(f"请在命令行显式提供一次 {option} 文件路径", pytrace=False)
        # 把唯一的值转换成 Path 路径对象，append 放到列表末尾。
        paths.append(Path(values[0]))
    # 接下来可能因为登记不一致而失败，单独处理这种错误。
    try:
        # *paths 像 JS 的 ...paths，把两条路径分别传给校验函数，成功得到 Settings 配置。
        settings = load_probe_settings(*paths)
    # ValueError 表示输入不符合校验要求，as 把这个异常暂存为 exc。
    except ValueError as exc:
        # 这里只取校验器提供的受控错误说明，后续交给 pytest.fail。
        error = str(exc)
```

**手动跟一次**　教学示例中显式给了两份匹配的清单，路径列表从空变成两项，[校验函数](../../../backend/tests/probe_target.py)比对成功后，夹具再覆盖默认配置并返回 settings，探活函数才有机会运行。删掉运行清单参数，第二次循环就会失败，连初始化都不会开始。代价是只想测试 Redis 也要登记完整目标。这里证明的是入口检查，实际连接身份见[取连接时的检查](001-test-targets.md#连接池重新取连接时为什么还要检查身份)。

**思考题**　开发数据库能正常连接，集成测试却没有配置专用目标。可以先连开发库，测试结束再回滚吗？

**参考答案**　不可以。回滚只能撤销当前事务里还没提交的操作。测试可能提交事务，或者另开连接。TC-DB-001 要求显式启用集成测试却缺少目标时，在连接前就失败。

**可选练习**　只读 Redis 的探活缺了 PostgreSQL 登记，会执行 `PING` 吗？不会。三个探活共用完整目标检查。[TC-DB-001 负例](../../TEST_PLAN.md#81-后端pytest)只开开关时得到 `guard exit=1; initializations=0`。

---

## 连接池重新取连接时为什么还要检查身份

**P0.6-06-A · 测试 · 独立 PostgreSQL 实测**　[TC-DB-002](../../TEST_PLAN.md#81-后端pytest)　｜　原第 2 课

假设[测试目标登记](001-test-targets.md#测试怎么知道自己连的是哪个库)已经通过。现在想象数据库连接断了，应用用原地址重连，实际却到了对照库。就像前端的接口地址没变，代理后面的服务却换了。只在启动时比较地址会漏掉这次变化。

SQLAlchemy 的 Engine 管理一组可复用的连接，这组连接叫连接池。调用方要从池里借连接时，[身份检查](../../../backend/tests/pg_identity.py)用目标登记和预期角色核对服务端实际身份。不符合就拒绝交出连接。下面的测试事先装好了一个名叫 `route` 的回调，开关决定下一次连接去哪里。

**读源码**　[test_pg_identity.py · test_probe_rechecks_after_dispose](../../../backend/tests/integration/test_pg_identity.py#L46-L56)

```python
    # 把保护逻辑装到引擎。第三个参数指定预期的探活角色。
    guard_pool(engine, pg.target, "qa_probe")
    # 无论测试结果怎样，都要释放池资源。
    try:
        # async with 等待借出连接，命名为 conn。离开缩进时归还。
        async with engine.connect() as conn:
            # text 包装 SQL，scalar 读首行首列。await 等待查询完成，assert 在角色名不匹配时让测试失败。
            assert await conn.scalar(text("SELECT current_user")) == "qa_probe"
        # 释放当前池，迫使下次用新连接。这里已退出上面的借用范围。
        await engine.dispose()
        # 打开测试开关，回调会把实际连接指向对照库，表面配置不变。
        redirected = True
        # 下面必须发生指定异常，且原因中包含 database_ok。缺少异常也算失败。
        with pytest.raises(IdentityError, match="database_ok"):
            # 尝试借第二条连接。预期在进入缩进之前被拒绝。
            async with engine.connect() as conn:
                # 如果能执行这句，说明错误的连接已经交给调用方。
                pytest.fail("重建连接池后仍须验证目标")
    # finally 包含最后一次清理，断言失败也会执行。
    finally:
        # 等待引擎释放新池占用的资源。
        await engine.dispose()
```

**两次借用**　第一次连接 `qa_run` 库，查询返回角色 `qa_probe`。第二次实际改用角色 `qa_other` 连接对照库 `qa_control`，取连接时抛出 `IdentityError`。即便账号密码正确也不能弥补库名不符。代价是每次取连接都要核对身份；这里是测试库防护，不能据此声称正式租户授权已经实现。见 [TC-DB-002 实测](../../TEST_PLAN.md#81-后端pytest)。

**思考题**　登录成功，能证明账号适合做只读探活吗？

**参考答案**　不能。拥有建库权限的账号也能登录。检查会读取服务器记录的角色权限，在探活代码执行前拒绝这样的账号。

**可选练习**　在 `test_probe_rechecks_after_dispose` 里找出第二次连接改到对照库的位置。答案是 `redirected = True` 使 `route` 替换驱动的连接参数。

## 变更记录

- 2026-12-28 · V1.1 · 图解配置和实际连接的两次核对。

- 2026-12-27 · V1.0 · 从原学习目录按模块整理，沿用原课的源码和验证记录。
