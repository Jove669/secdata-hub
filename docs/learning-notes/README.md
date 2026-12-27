# 技术学习笔记

> 文档版本：V1.35
> 文档状态：部分实现
> 最后更新：2026-12-27
> 上级索引：[INDEX.md](../INDEX.md)

## 每轮怎么学

**一次只选一个问题，留 10～15 分钟。** 先读场景，猜一下哪一步会失败，再顺着代码里的中文注释往下读。可以暂时遮住参考答案，用自己的话解释发生了什么。练习自愿，源码链接只供想继续调试时使用。

- **先看熟悉的 Vue 请求**　[12 健康检查](#第十二课--为什么有两个健康检查接口) · [13 请求编号](#第十三课--前端怎么拿到一次请求的编号) · [14 并发请求](#第十四课--两个请求怎么分清彼此)
- **从表单到错误提示**　[17 错误响应](#第十七课--vue-收到的错误是怎么生成的) · [18 字段提示](#第十八课--报错时还能保住正确的-400-吗) · [19 日志写到一半](#第十九课--日志只写了一半还要重试吗)
- **从启动到发送响应**　[20 安全报告启动失败](#第二十课--怎样告诉服务器启动失败又不泄露配置) · [21 收到 200 还会中断](#第二十一课--收到-200为什么正文还会断)
- **连接数据库**　[22 密码里的特殊字符](#第二十二课--密码里有-连接地址怎么拼)
- **开发启动**　[23 看懂命令退出码](#第二十三课--打印了版本号为什么还是失败) · [24 判断容器健康](#第二十四课--unhealthy-里也有-healthy怎么判断服务能用) · [25 判断 API 就绪](#第二十五课--收到-200后端就准备好了吗) · [26 中断后重试](#第二十六课--启动到一半按了-ctrlc重来会怎样)
- **进入业务开发**　[28 从空基线到用户表](#第二十八课--第一张表为什么接在-0001-后面) · [P1-01 开发交接](../DEVELOPMENT_PLAN.md#下一轮开发交接)
- **部署入门，P8 再读**　[27 区分命令和后台引擎](#第二十七课--docker-有版本号为什么启动不了)
- **敏感字段怎么保护**　[15 选择字段](#第十五课--日志里为什么没有密码) · [16 长度边界](#第十六课--多一个字符测试怎么发现错误)
- **测试连到了哪里**　[01 目标登记](#第一课--测试怎么知道自己连的是哪个库) · [02 借连接时核验](#第二课--为什么要在取连接时检查)
- **事务里谁能看到什么**　[03 回滚](#第三课--用-mysql-经验理解-postgresql-回滚) · [04 保存点](#第四课--调用两次-commit-后谁能看到数据) · [05 主键冲突](#第五课--捕获异常后为什么还要回滚) · [06 另一条连接](#第六课--为什么回滚后还要换连接检查) · [07 提交可见性](#第七课--自己查到了别人也能查到吗)
- **多个任务同时运行**　[08 锁等待](#第八课--查不到这条记录为什么插入还要等) · [09 两个实例](#第九课--为什么两个进程都能插入主键-1) · [10 断线后的清理](#第十课--连接断了删除成功了吗)
- **测试真的够了吗**　[11 行覆盖率](#第十一课--行覆盖率-100-还缺什么) · [五篇设计专题](#索引)

**阅读约定**　每课的 Python 片段来自链接中的项目文件，保留原语句、原注释与函数内缩进，另加的中文教学注释只存在于本导读。片段需要原文件的上下文。第 1～10 课围绕隔离测试，示例里的数字代表测试标记。第 11 课区分历史报告和当前测试。第 12～27 课看后端入口、日志、测试、数据库配置、开发启动与部署，临时路由只在测试中存在。测试数字对应各次记录，不表示今天重跑了所有环境。

### 编码轮导读怎么写

1. 从实际调用处说起。说明用户遇到了什么、谁传入哪些值、函数返回什么、它只负责哪一步。用 Vue、JavaScript、TypeScript 或 MySQL 类比，指出差异。先讲清陌生概念，避免假定读者已经会 SQLAlchemy、异步 API 或 Agent。
2. 用具体输入说明直观写法在哪一步出错，再解释项目为何这样处理、付出了什么代价和哪些问题仍无法解决。无法从源码、设计或测试确认的理由，不当成历史事实。
3. 选 5～15 行真实核心代码，给出文件、函数和位置。把中文教学注释直接放在要解释的语句上方，顺着读懂语法、方法、参数、返回值和出错后果。尤其解释 `await`、`scalars()`、`.all()`、`assert`。取消行号表和按行号跳读。复杂调用拆解成等价示例时标明“教学示例”。源码仅保留必要注释。
4. 用同一组数据比较成功与失败，跟踪状态并给出验证入口。区分历史实测、当前实现、设计推演与未测分支。最后留一道思考题、参考答案和可选练习。长专题分节，每节能独立读懂。示例见[第十九课](#第十九课--日志只写了一半还要重试吗)。

主代理统一整理工程证据，主对话只给简短汇总和一个必读入口。学员选择亲手实现时先约定范围和验收点，练习只用合成数据和隔离环境。没有选择练习时主代理继续已授权工作。不把提供答案写成学员已掌握，也不代签验收。

### 第一课 · 测试怎么知道自己连的是哪个库

你在 Vue 里切换过开发和生产的接口地址。如果测试忘填专用地址，程序沿用默认配置，看到“连接成功”也可能测错库。

打开[三个探活测试](../../backend/tests/integration/test_dependencies.py)会看到参数 `probe_settings`。这是 Pytest 的夹具，即测试开始前按名字调用的准备函数。它接收命令行配置，用登记文件和本次运行清单核对 PostgreSQL 与 Redis。通过才交出测试配置，未启用集成测试则跳过。下面看已启用的分支。

**读源码**　[tests/conftest.py · probe_settings](../../backend/tests/conftest.py#L73-L83)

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

**手动跟一次**　教学示例中显式给了两份匹配的清单，路径列表从空变成两项，[校验函数](../../backend/tests/probe_target.py)比对成功后，夹具再覆盖默认配置并返回 settings，探活函数才有机会运行。删掉运行清单参数，第二次循环就会失败，连初始化都不会开始。代价是只想测试 Redis 也要登记完整目标。这里证明的是入口检查，连接到谁还要看下一课。

**思考题**　开发数据库能正常连接，集成测试却没有配置专用目标。可以先连开发库，测试结束再回滚吗？

**参考答案**　不可以。回滚只能撤销当前事务里还没提交的操作。测试可能提交事务，或者另开连接。TC-DB-001 要求显式启用集成测试却缺少目标时，在连接前就失败。

**可选练习**　只读 Redis 的探活缺了 PostgreSQL 登记，会执行 `PING` 吗？不会。三个探活共用完整目标检查。[TC-DB-001 负例](../TEST_PLAN.md#81-后端pytest)只开开关时得到 `guard exit=1; initializations=0`。

### 第二课 · 为什么要在取连接时检查

上一课把目标地址核对过了。现在想象数据库连接断了，应用用原地址重连，实际却到了对照库。就像前端的接口地址没变，代理后面的服务却换了。只在启动时比较地址会漏掉这次变化。

SQLAlchemy 的 Engine 管理一组可复用的连接，这组连接叫连接池。调用方要从池里借连接时，[身份检查](../../backend/tests/pg_identity.py)用目标登记和预期角色核对服务端实际身份。不符合就拒绝交出连接。下面的测试事先装好了一个名叫 `route` 的回调，开关决定下一次连接去哪里。

**读源码**　[test_pg_identity.py · test_probe_rechecks_after_dispose](../../backend/tests/integration/test_pg_identity.py#L46-L56)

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

**两次借用**　第一次连接 `qa_run` 库，查询返回角色 `qa_probe`。第二次实际改用角色 `qa_other` 连接对照库 `qa_control`，取连接时抛出 `IdentityError`。即便账号密码正确也不能弥补库名不符。代价是每次取连接都要核对身份；这里是测试库防护，不能据此声称正式租户授权已经实现。见 [TC-DB-002 实测](../TEST_PLAN.md#81-后端pytest)。

**思考题**　登录成功，能证明账号适合做只读探活吗？

**参考答案**　不能。拥有建库权限的账号也能登录。检查会读取服务器记录的角色权限，在探活代码执行前拒绝这样的账号。

**可选练习**　在 `test_probe_rechecks_after_dispose` 里找出第二次连接改到对照库的位置。答案是 `redirected = True` 使 `route` 替换驱动的连接参数。

### 第三课 · 用 MySQL 经验理解 PostgreSQL 回滚

一个 FastAPI 测试向隔离库的 sample 测试表写了数据，下一条测试希望看到原来的样子。可以把模式 A 想成 MySQL InnoDB 的 `START TRANSACTION` 配合 `ROLLBACK`。[夹具](../../backend/tests/pg_transaction.py)先在外层开启事务，临时接口通过同一连接写入，退出时夹具负责回滚。

只看请求返回 200，无法证明已经清理。甚至只看接口写入的那一条消失，也可能是请求自己清掉了。测试因此放了三个数字。原有的 0、请求前写的 1、请求内写的 2。输入是正常返回或故意抛错两种场景，目标是退出后从独立连接只读到 0。

**读源码**　[test_pg_transaction.py · test_rollback_on_exit](../../backend/tests/integration/test_pg_transaction.py#L77-L83)

```python
    # assert 像测试里的 expect。确认 FastAPI 的依赖替换表已经还原，下一条测试不会借错连接。
    assert app.dependency_overrides == original
    # 同时检查 SQLAlchemy 包装连接和底层驱动都已关闭。这是这套隔离测试的要求。
    assert writer.closed and driver.is_closed()
    # 再借一条观察连接，退出 async with 时会自动归还。
    async with app_engine.connect() as observer:
        # await 等底层连接返回。括号让 Python 先拿到结果，再取驱动对象。
        reader = (await observer.get_raw_connection()).driver_connection
        # pid 是查询 pg_backend_pid() 的 SQL。scalar 取一个值，确认观察者和写入者来自不同数据库进程。
        assert await observer.scalar(pid) != writer_pid
        # markers 查已排序的 marker 列。scalars 取每行第一列，await 等结果，.all() 把值收成列表。
        assert (await observer.scalars(markers)).all() == [0]
    # 观察结束后，再查一次这条连接也已关闭。
    assert observer.closed and reader.is_closed()
```

**跟着数字走**　请求内的列表从 `[0,1]` 变成 `[0,1,2]`。一个分支成功返回，另一个在写入后抛错，两次退出后都读到 `[0]`。[实测记录](../TEST_PLAN.md#81-后端pytest)覆盖两条路径。代价是要额外开连接核对，而且这套回滚只能管理加入外层事务的写入。

**思考题**　如果只在请求中写入 `2`，退出后它消失了，能证明外层事务回滚了吗？

**参考答案**　不能。请求会话关闭时就可能撤销自己的写入。所以还要在请求的保存点之前写入 `1`，检查它也消失，同时确认原有的 `0` 还在。

**可选练习**　找出验证新连接的断言。答案是比较两次 `pg_backend_pid()` 的结果，当时两次连接由不同的 PostgreSQL 后端进程处理。

### 第四课 · 调用两次 commit 后，谁能看到数据

接口保存两次，每次都执行 `commit()`。如果测试只在最后调用一次回滚，普通数据库连接上已提交的数据会留下。为什么这里能清掉？

[模式 A](../../backend/tests/pg_transaction.py)把会话绑到已有外层事务，设置 `join_transaction_mode="create_savepoint"`。保存点是事务里的局部回退位置。像在 MySQL 里释放一个保存点，外层事务还在。下面是临时路由循环的内部，输入依次为标记 1、2，每次都要比较写入者和旁观者的结果。

**读源码**　[test_pg_transaction.py · test_session_commits_preserve_outer_transaction](../../backend/tests/integration/test_pg_transaction.py#L104-L115)

```python
            # execute 执行插入，字典把 marker 的值绑定到占位符 :marker，避免拼接 SQL。
            await session.execute(text("INSERT INTO sample VALUES (:marker)"), {"marker": marker})
            # 查询数据库进程编号，确认会话和夹具仍在同一连接上。
            assert await session.scalar(pid) == writer_pid
            # 确认确实存在嵌套事务，也就是保存点保护的范围。
            assert writer.in_nested_transaction()
            # await 等待本次会话提交。此处释放的是本次保存点。
            await session.commit()

            # 直接从外层连接读，避免通过 Session 查询时自动开始下一次事务。
            # 会话这轮事务结束，not 表示预期它已不活跃。
            assert not session.in_transaction()
            # 外层连接上不应再有这个保存点。
            assert not writer.in_nested_transaction()
            # is 检查是否仍是同一个外层事务对象，is_active 检查它是否还有效。
            assert writer.get_transaction() is outer and outer.is_active
            # 再问数据库实际事务编号。只看 Python 对象还不够。
            assert await writer.scalar(xid) == outer_xid
            # scalars 取查询结果每行首列，.all() 收成列表，与本次期望值比较。
            assert (await writer.scalars(markers)).all() == expected
            # 新开连接检查可见数据。函数内部要求它只读到原来的 0。
            await check_independent_reader()
```

**两次提交**　第一次写入者读到 `[0,1]`，第二次读到 `[0,1,2]`，两次旁观者都只读到 `[0]`。如果外层事务被提交，编号或活跃状态会改变，旁观者也可能读到新行。这套测试能检验回滚隔离，真正的提交可见性需要第七课的模式 B。见 [TC-DB-004](../TEST_PLAN.md#81-后端pytest)。

**思考题**　能由此推断普通接口提交后也能回滚吗？

**参考答案**　不能。普通会话如果自行管理最外层事务，成功提交就已生效。之后的回滚无法撤销这次提交。

**可选练习**　找到验证两次提交仍属于同一个数据库事务的断言。答案是 `assert await writer.scalar(xid) == outer_xid`。

### 第五课 · 捕获异常后，为什么还要回滚

一次保存想插入两条记录。第一条成功，第二条撞了主键。习惯了 JS 的 `catch`，很容易捕获错误后马上刷新列表。可 Python 能继续执行，不代表 PostgreSQL 也愿意接受下一条查询。

在 [模式 A](../../backend/tests/pg_transaction.py) 中，保存点之前已有 `[0,1]`，之后成功写了 2。测试故意再写 1，目标是恢复会话、保留外层事务，验证恢复后还可以继续写。

**读源码**　[test_pg_transaction.py · test_savepoint_rollback_recovers_after_duplicate_key](../../backend/tests/integration/test_pg_transaction.py#L151-L164)

```python
        # pytest.raises 期望下面抛出完整性错误，as 保存异常信息以便检查。
        with pytest.raises(IntegrityError) as duplicate:
            # 重复插入主键 1。await 等数据库答复，实际得到异常。
            await session.execute(text("INSERT INTO sample VALUES (1)"))
        # value 是捕获到的异常，orig 指向底层错误，sqlstate 23505 表示唯一性冲突。
        assert duplicate.value.orig.sqlstate == "23505"
        # 捕获 Python 异常后，PostgreSQL 仍会拒绝当前事务段内的查询。
        # 继续查询，预期仍会出现数据库访问错误。
        with pytest.raises(DBAPIError) as aborted:
            # 即便只读 marker 列也会失败，拿不到结果列表。
            await session.scalars(markers)
        # 25P02 表示当前事务段已处于失败状态，与上一条冲突的原因不同。
        assert aborted.value.orig.sqlstate == "25P02"

        # 等待会话回滚到保存点。这会撤销这个范围内之前成功的写入。
        await session.rollback()
        # 检查会话结束了这段事务。
        assert not session.in_transaction()
        # 外层连接也已退出嵌套事务。
        assert not writer.in_nested_transaction()
        # 确认原来的外层事务仍然活跃。
        assert writer.get_transaction() is outer and outer.is_active
        # 数据库返回的事务编号也必须没变。
        assert await writer.scalar(xid) == outer_xid
        # 查询首列并收集所有值，现在只剩 0 和 1。
        assert (await writer.scalars(markers)).all() == [0, 1]
```

**恢复后**　从 `[0,1,2]` 出发，重复 1 得到 `23505`，直接查得到 `25P02`，回滚后是 `[0,1]`。再写 3 成功，变成 `[0,1,3]`。代价是同一保存点内的成功写入也被撤销。这里只解释 PostgreSQL 这条路径，不能推断每种 MySQL 错误都会产生相同行为。见 [TC-DB-005](../TEST_PLAN.md#81-后端pytest)。

**思考题**　执行 `session.rollback()` 后，为什么 `1` 还在，`2` 却消失了？

**参考答案**　[测试夹具](../../backend/tests/pg_transaction.py)让请求会话通过保存点加入外层事务。回滚会撤销保存点之后的全部写入，包括之前成功写入的 `2`。外层写入的 `1` 得以保留，同一会话又能写入 `3`。

**可选练习**　预测测试退出后新连接能看到哪些记录。答案是只有基线 `0`，因为夹具最后还会回滚整个外层事务。

### 第六课 · 为什么回滚后还要换连接检查

在 Vue 的两个标签页里同时保存，撤销 A 页的编辑并不会撤销 B 页发出的请求。同理，测试夹具只管自己的事务。A 用夹具的连接 `writer`，B 另开 `bypass`。测试目标是判断这座临时库还能不能安全交给下一例。

直觉上，回滚后查到基线 `[0]` 就算干净。但 B 如果已经插入 2，尚未提交，A 仍能读到 `[0]`。所以[夹具](../../backend/tests/pg_transaction.py)还要检查表上是否有其他写事务。

**读源码**　[test_pg_transaction.py · test_pending_writer_disables_database](../../backend/tests/integration/test_pg_transaction.py#L256-L266)

```python
    # text 把按编号排序的 SQL 包装成 SQLAlchemy 能执行的语句。
    markers = text("SELECT marker FROM sample ORDER BY marker")
    # 先创建独立引擎，再从它借出 B 连接。离开缩进时按相反顺序释放。
    async with fault_db.engine() as other, other.connect() as bypass:
        # 预期隔离检查报错，match 还要求原因符合预期，不能拿任意异常算通过。
        with pytest.raises(IsolationError, match="仍有其他写事务") as violation:
            # 进入负责回滚的测试范围，A 由夹具交给我们。
            async with rollback_case(app, fault_db) as writer:
                # 故意绕开 A，用 B 插入 2，先不提交。
                await bypass.execute(text("INSERT INTO sample VALUES (2)"))
                # await 等查询结束，scalars 只取每行第一列，.all() 收集成列表。B 能看见自己的写入。
                assert (await bypass.scalars(markers)).all() == [0, 2]
                # 同一条 SQL 交给 A，读不到 2。退出缩进才触发夹具的回滚和检查。
                assert (await writer.scalars(markers)).all() == [0]

        # 检查隔离错误没有夹带另一个异常的上下文。
        assert violation.value.__context__ is None
        # 同时验证 A 已关闭、B 仍在事务中，确认没有把两个连接混为一谈。
        assert writer.closed and bypass.in_transaction()
        # B 的写入需要由 B 自己回滚，避免继续持有锁。
        await bypass.rollback()
```

**分三种时刻看**　没有越界时，夹具回滚且核验通过，基线仍是 `[0]`。B 已提交时，A 回滚后新连接看到 `[0,2]`。B 未提交时，新连接可能只见 `[0]`，却仍有写锁。后两种都会停用测试库，代价是得换隔离环境。见 [TC-DB-006](../TEST_PLAN.md#81-后端pytest)。

**思考题**　如果 B 还没提交，新连接只查到原来的 `0`，可以把库交给下一条测试吗？

**参考答案**　不能。B 随后提交就可能影响下一条测试。[夹具](../../backend/tests/pg_transaction.py)会先查这张表是否还留有写锁，再查已经提交的数据。发现异常就停用这个测试库。

**可选练习**　找出 B 写完还没提交时两条连接各自读到的值。答案在 `test_pending_writer_disables_database`，B 看到 `[0, 2]`，A 只看到 `[0]`。

### 第七课 · 自己查到了，别人也能查到吗

Vue 的保存请求显示成功，刷新列表却没变化。只在处理保存的那个连接里执行一次 SELECT，无法证明另一个请求读得到新记录。模式 B 用三条独立连接，A 写 1、B 写 2、C 模拟刷新。A 最终提交，B 最终回滚。

提交前，A 看见 `[0,1]`，B 看见 `[0,2]`。下面定义一个观察函数，输入是这次期望看到的编号列表。它检查真实查询结果，再返回观察事务自己的编号。

**读源码**　[test_pg_commit.py · test_commit_and_rollback_visibility](../../backend/tests/integration/test_pg_commit.py#L64-L76)

```python
# 下面在三条连接都已取得的范围内。C 负责观察 A 和 B 的真实提交。
        # 每次观察都结束自己的事务，避免复用之前的数据库快照。
        # async def 声明异步函数。expected 是整数列表，箭头标注结果是字符串。
        async def observe(expected: list[int]) -> str:
            # begin 为 C 开一个事务。每次离开都会结束这次观察，下一次不会沿用旧事务。
            async with observer.begin():
                # scalar 取数据库进程号，not in 排除 A、B。assert 条件不满足就让测试失败。
                assert await observer.scalar(pid) not in writers
                # 等单列查询结束，再把全部值收成列表。用实际结果和调用时传入的预期值比较。
                assert (await observer.scalars(markers)).all() == expected
                # 查询并返回 C 的事务编号，用于后续检查每次观察是否独立。
                return await observer.scalar(xid)

        # 第一次刷新，两边都还没提交，预期只有原来的 0。
        before = await observe([0])
        # 这个测试参数决定先提交 A 还是先回滚 B。这里摘取先提交的一支。
        if commit_first:
            # keep 绑定 A。这里由会话管理真正的外层事务，提交会对其他连接生效。
            await keep.commit()
            # 核对 A 的事务已结束，同时 B 的事务仍在。
            assert not a.in_transaction() and b.in_transaction()
            # 第二次刷新，C 应当看到 A 已提交的 1。
            between = await observe([0, 1])
            # 撤销 B 还没有提交的 2。
            await discard.rollback()
```

**预测 C 的列表**　先提交 A，三次刷新依次得到 `[0] → [0,1] → [0,1]`。先回滚 B，顺序变成 `[0] → [0] → [0,1]`。若把 C 换成 A，自读会让第一步就多出 1，误以为已经保存成功。代价是占用独立连接，要单独安排清理。这里没有 Vue 缓存，测到的是数据库可见性。

**思考题**　A 已提交，B 还没回滚。此时刷新列表，C 会看到什么？

**参考答案**　看到 `[0, 1]`。A 的提交已经生效，B 的 `2` 仍未提交。随后 B 回滚，C 再查仍是 `[0, 1]`。

**可选练习**　把顺序改成 B 先回滚，预测中途刷新时的结果。答案是 `[0]`，此时 A 还没提交。可以对照[两组实测](../TEST_PLAN.md#81-后端pytest)。

### 第八课 · 查不到这条记录，为什么插入还要等

两个保存请求都想插入编号 1。A 先插入但没有提交，B 在自己的列表里看不到 1，于是也要插入。只看 SELECT 就决定“肯定能写入”会出错，数据库还要保证主键唯一。若 A 稍后提交，两个 1 就冲突了。

测试用第三条连接观察 PostgreSQL 的等待关系。输入是 A 和 B 的数据库进程编号。成功的证据是数据库明确指出 B 正在等 A，不能只靠程序暂停了一段时间来猜。

**读源码**　[test_pg_commit.py · test_lock_wait_and_timeout](../../backend/tests/integration/test_pg_commit.py#L119-L132)

```python
        # 定义异步观察任务，外层会让它和 B 的插入一起推进。
        async def observe_wait():
            # pg_blocking_pids 返回阻塞 B 的进程号数组。= ANY 检查 A 是否在里面，两个冒号参数由 participants 绑定。
            blocked = text("SELECT :holder = ANY(pg_blocking_pids(:waiter))")
            # 同时限制观察时间并开启观察事务，出错也会退出两层范围。
            async with asyncio.timeout(3), observer.begin():
                # 花括号建立集合并去重。长度恰为 3，才说明观察者和两个写入者不同。
                assert len({holder_pid, waiter_pid, await observer.scalar(pid)}) == 3
                # 只按数据库报告的阻塞关系推进，轮询间隔不决定操作顺序。
                # 最多检查 100 次。下划线表示只关心次数，不使用循环序号。
                for _ in range(100):
                    # 把参数交给 SQL，scalar 取回一个真假值。只有数据库确认了阻塞才继续。
                    if await observer.scalar(blocked, participants):
                        # 找到目标关系，立即结束循环。
                        break
                    # 还没找到就让出执行机会约 10 毫秒，其他协程可以继续。
                    await asyncio.sleep(0.01)
                # Python 的 for...else 里，循环耗尽且没有 break 才会进入 else。
                else:
                    # 没有直接证据就判失败，不能把等待超时本身当成证据。
                    pytest.fail("未观察到指定事务间的锁等待")
                # 即使确认了阻塞，普通读仍只能看到 0。锁等待和读可见性是两件事。
                assert (await observer.scalars(markers)).all() == [0]
            # 测试参数选择是否主动释放 A。
            if release:
                # 回滚 A 让 B 有机会继续完成插入。
                await holder.rollback()
```

**两种结局**　B 先成功写了 2。A 及时回滚时，B 随后写入 1 并提交，最后读到 `[0,1,2]`。A 不释放时，B 等待超时得到 `55P03`，测试程序回滚两边，最终只有 `[0]`。[TC-DB-008](../TEST_PLAN.md#81-后端pytest)测的是这两个分支，测试的超时时长不能直接当作业务请求的配置。

**思考题**　B 在等待前还成功插入了 `2`。如果等待超时，程序回滚 B 的整个事务，`2` 能留下吗？

**参考答案**　不能。两次写入属于同一事务，`2` 还没有提交。回滚后，先前成功的写入也会撤销。

**可选练习**　换成 A 在超时前回滚，B 继续写入并提交，预测最终数据。答案是 `[0, 1, 2]`。原有的 `0` 保留，`1` 和 `2` 都来自 B。

### 第九课 · 为什么两个进程都能插入主键 1

上课插入同一主键要等，为什么两组自动化测试都能写入 1？想象两个 MySQL 实例里都有一张叫 sample 的表，唯一性约束只管各自的表。这里是两个进程各自创建一个独立 PostgreSQL 实例，输入是公共主键 1 和专属标记 11 或 22。

如果两边都只写 1，读错库也可能得到“正确”列表。如果先跑完一边再开另一边，也无法证明同时写入时互不干扰。测试让两边互相发阶段通知，强制写入时间重叠。

**读源码**　[test_pg_parallel.py · _exercise](../../backend/tests/integration/test_pg_parallel.py#L43-L56)

```python
    # check 会借新连接读表，对比有序列表。先确认各自都是干净的基线。
    await check([0])
    # 双方都发出并收到 ready 才继续，避免一方还未准备好。
    await synchronize("ready")
    # 固定谁先写，且第一笔必须等第二笔插入成功后才可提交。
    # retire_first 为假的一方先等待，让另一方先写。
    if not retire_first:
        # 管道等待会阻塞。to_thread 把等待工作交给线程，await 等它完成。
        await asyncio.to_thread(_wait_for, peer, "first-inserted")
    # 开启事务，正常离开时提交，抛异常时回滚。
    async with engine.begin() as writer:
        # 用一条 SQL 插入公共值 1 和当前进程专属的参数 marker。
        await writer.execute(text("INSERT INTO sample VALUES (1), (:marker)"), {"marker": marker})
        # 先写的一方此时仍在事务里。
        if retire_first:
            # 向对方发出已插入通知，对方才开始插入相同的 1。
            await asyncio.to_thread(peer.send, "first-inserted")
        # 双方都完成插入后才退出缩进提交。因此不能靠先后错开躲过冲突。
        await synchronize("inserted")

    # 等双方提交都结束，才做独立读取。
    await synchronize("committed")
    # 结果必须包含自己的 marker。读到对方的标记就会失败。
    await check([0, 1, marker])
    # 两边检查都通过，才进入下一阶段的回收。
    await synchronize("verified")
```

**跟一次并行运行**　A 插入 1、11，B 插入 1、22。A 只见 `[0,1,11]`，B 只见 `[0,1,22]`。若误用同一张表，第二个插入会等待，双方无法正常会合。测试还核对了不同的进程、实例和端口，并交换顺序重跑。代价是独立实例消耗更多资源，不能凭它推断共享业务表没有锁竞争。见 [TC-DB-009](../TEST_PLAN.md#81-后端pytest)。

**思考题**　如果两边都只查到 `[0, 1]`，单看查询结果能证明它们读的是各自的库吗？

**参考答案**　不能。两边的数据完全相同，读错库也可能得到相同结果。所以 A 额外写入 `11`，B 写入 `22`。提交后 A 必须只看到 `[0, 1, 11]`，B 必须只看到 `[0, 1, 22]`。

**可选练习**　B 先回收，A 再写入 `99`。预测 A 重新连接后能看到什么。答案是 `[0, 1, 11, 99]`。

### 第十课 · 连接断了，删除成功了吗

你在 Vue 点击删除，网络突然断开。重发之前需要知道服务器究竟有没有执行。本项目回收一次性测试库时同样会遇到“操作已完成，确认没收到”的情况。直接按名字再删一次，可能碰到刚创建的同名库。

下面只读[故障测试](../../backend/tests/integration/test_pg_cleanup.py)。输入是本次运行登记的隔离资源 `allocation`，结果要同时满足“确认原目标已不存在”和“删除尝试只有一次”。这个例子不能拿来清理开发库。

**读源码**　[test_pg_cleanup.py · test_disconnect_after_drop_recovers_without_second_drop](../../backend/tests/integration/test_pg_cleanup.py#L140-L154)

```python
# 下面在测试函数内部。外层已经保存原操作 drop，并将 attempts 初始化为 0。
    # 定义只在本测试生效的替代函数，接收管理连接和已登记的目标。
    async def disconnect_before_confirmation(manager, target):
        # nonlocal 表示修改外层函数里的计数变量，类似 JS 闭包保留的变量。
        nonlocal attempts
        # 每次进入都记一次，哪怕最终没有收到确认。
        attempts += 1
        # 调用预先保存的原操作并等待完成，确保故障发生在操作之后。
        await drop(manager, target)
        # 在调用方确认之前断开这条管理连接，制造结果不明的情况。
        manager.terminate()

    # monkeypatch.context 限定替换的作用范围，离开后自动恢复。
    with monkeypatch.context() as patch:
        # 把测试用的断连函数临时装到实际回收路径上。
        patch.setattr(pg_sandbox, "_drop_target", disconnect_before_confirmation)
        # 预期驱动报告连接不可用，没出现这个错误也算测试失败。
        with pytest.raises(asyncpg.InterfaceError):
            # 调用正常回收入口，等待刚才安排的断连发生。
            await allocation.release()
        # 检查记录已转为待核验，普通重试被拒绝，对照库没有被改动。
        await _check_pending(allocation)
        # 重新取得管理连接，不能继续相信已断开的旧连接。
        async with allocation.manager() as manager:
            # 重新查原目标，not 要求核对结果为不存在。
            assert not await pg_sandbox._target_present(manager, allocation.sandbox.target)
        # 只在测试确认后走显式恢复分支，处理这笔待核验记录。
        await allocation.release(recover=True)
        # 验证计数仍为 1，防止恢复过程中偷偷重复删除。
        assert attempts == 1
```

**两条断线时间线**　先登记 `pending_review`，再尝试删除。执行后断线，登记仍待核验，确认原实例里目标名和编号均不存在后完成恢复，计数仍为 1。执行前断线也会待核验，但目标可能还在。身份变化、登记被改或仍有连接占用都不能贸然继续。代价是需要保留登记并复核，不能承诺所有中断都会自动清理。只有原管理进程仍在，才能用内存中的创建证据和登记一起判定归属。磁盘文件或名称前缀不能单独授权删除，管理进程整体崩溃与协程取消仍未验证。见 [TC-DB-010 的九个场景](../TEST_PLAN.md#81-后端pytest)。

**思考题**　重新连接后，发现原来的库名还在，可以直接重试删除吗？

**参考答案**　不能。同名库可能已经换了主人，甚至已经是另一个库。要核对本次创建登记、实例、库名、数据库编号（OID）、所有者和连接占用，再决定是否回收。

**可选练习**　已确认是原实例，原库名和 OID 都查不到了，还要再删一次吗？不用。测试中重新核验后确认已回收，删除只执行了一次。

### 第十一课 · 行覆盖率 100% 还缺什么

你给 Vue 写了 `ready ? '就绪' : '未就绪'`。只传一次 false，这行也执行过了。覆盖率报告里的“执行过”能告诉你测试走到了哪里，却无法告诉你 true 时页面有没有写反。

[2026-12-20 的分层报告](../TEST_PLAN.md#后端分层覆盖率)里，health.py 当时的 20 行都跑过。当时只用依赖未初始化的情况检查了就绪接口。下面摘的是**当前**[单测](../../backend/tests/unit/test_health.py)，它向进程内 FastAPI 发请求，输入是两项都未初始化，目标是精确核对 503 和每项结果。

**读源码**　[test_health.py · test_readyz_is_503_when_dependencies_uninitialized](../../backend/tests/unit/test_health.py#L54-L64)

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

**试着找遗漏**　两项都不可用，返回 503，以上检查全过。假如有人把实现写成“永远返回 503 和两个不可用”，这一个测试仍然会通过。后来 [第 35 轮](../TEST_PLAN.md#就绪探针单元验证)用模拟结果补测了四种组合，包括两项都正常应返回 200。模拟能检查判断逻辑，真实连接仍需单独验证。

**思考题**　能据此说 PostgreSQL 和 Redis 都可用时，`/readyz` 一定返回 200 吗？

**参考答案**　不能。行覆盖率只记录哪些行执行过。还要在隔离环境中连接两个真实依赖，验证响应码、状态和两个依赖的结果。这条探活安排在 07。

**可选练习**　打开[2026-12-20 报告](../TEST_PLAN.md#后端分层覆盖率)，找出一个完全没运行的入口。参考答案是 `collector/__main__.py`，两层都缺 22 行。

### 第十二课 · 为什么有两个健康检查接口

FastAPI 启动后，Vue 可以请求两个根路径。启动工具用它们回答不同的问题。`GET /healthz` 问“应用还能回话吗”，`GET /readyz` 问“依赖都能用了吗”。这种用请求检查服务状态的接口叫探针，前面不用加 `/api/v1`。

假如只看进程有没有启动，数据库断开时仍可能把服务当成就绪。反过来，把一次数据库故障当成进程死亡，重启应用也未必解决问题。就绪处理器接收 FastAPI 提供的响应对象，检查两个依赖，返回状态字典，必要时还要改 HTTP 状态。

**读源码**　[api/health.py · readyz](../../backend/app/api/health.py#L35-L49)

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

**从正常到断线**　两项都真时，两个探针都返回 200。把数据库改为假，Redis 保持真，健康探针仍是 200，就绪探针变为 503、`not_ready`，两项详情分别为 `unavailable` 和 `ok`。代价是每次就绪检查都要访问依赖。接口只报告当时的状态，是否继续等待由调用方决定。见[合成故障验证](../TEST_PLAN.md#就绪探针单元验证)。

**思考题**　数据库断开后，为什么还能收到后端返回的 503？

**参考答案**　FastAPI 自己还在运行，所以可以告诉调用方依赖有故障。如果 FastAPI 也停止了，直连时可能连 HTTP 响应都收不到。

**可选练习**　只让 Redis 出故障，预测 `/readyz` 的结果。答案是 503，PostgreSQL 的详情为 `ok`，Redis 为 `unavailable`。

### 第十三课 · 前端怎么拿到一次请求的编号

在 Vue 中同时刷新两次列表，一次失败、一次成功。只说“刚才报错”很难找到是哪次请求。后端给每次响应带上 `X-Request-Id`。下面是 Axios 教学示例，假设已经配置好后端地址。

```js
// 请求头里的编号只是建议。真正用于排查的是服务端在响应头里返回的值。
const response = await axios.get('/healthz', {
  headers: { 'X-Request-Id': 'req-vue-36' }
})
console.log(response.headers['x-request-id'])
```

如果照抄客户端发来的值，有人可能在头里放入不合规文本，也可能给出两个互相冲突的值。[后端入口](../../backend/app/main.py#L90-L107)先调用下面的函数，把请求对象变成一个确定的字符串，再交给 `send_with_id` 写进响应头。

**读源码**　[main.py · _resolve_request_id](../../backend/app/main.py#L37-L48)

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

**对照两次请求**　发一次 `req-vue-36`，示例能读回同一个值。发两个相同的头，数量为 2，也会换成一个新 UUID。像 Axios 拦截器一样，这里统一处理所有请求，但代码在服务端，连后续分段发送响应的时机也要考虑。合法值仍可能重复，不能用来认证。见[请求编号验证](../TEST_PLAN.md#请求编号验证)。

**思考题**　前端发出 `req-vue/36`，排查问题时应该提供哪个编号？

**参考答案**　提供响应头里的新 UUID。斜杠不符合约定，后端已经换了编号。即使格式正确，客户端也能重复使用一个值，所以不能凭它确认用户身份。

**可选练习**　把示例里的请求头删掉，预测连续请求两次的结果。两次都应得到编号，且编号不同。

### 第十四课 · 两个请求怎么分清彼此

Vue 同时发出 A、B 两个请求，碰巧都用了 `req-first`。A 在等数据库，B 开始执行。如果把编号放到像 Pinia 那样的共享变量里，B 会覆盖 A 的值，A 恢复执行时就把日志写到了 B 名下。

[HTTP 入口](../../backend/app/main.py#L105-L107)用 `with trace_context(rid)` 包住处理和发送。传入外部请求编号，内部生成独立追踪编号。两个值保存在 ContextVar 中，可以把它理解成当前异步任务能读取的局部状态。它不会驱动页面更新，这个函数也不需要把编号逐层返回给调用方。

**读源码**　[core/logging.py · trace_context](../../backend/app/core/logging.py#L28-L39)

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

**模拟交错**　把实际 UUID 简写成 T1 和 T2。A 记下 `(req-first,T1)`，等待期间 B 记下 `(req-first,T2)`，A 继续时仍读到 T1，B 结束前仍读到 T2。改成共享变量，A 就可能读到 T2。[并发测试](../TEST_PLAN.md#请求追踪隔离验证)还核对了退出和中断恢复。

边界在创建新任务时。新任务默认复制创建时的上下文，独立后台工作仍需显式隔离，不能指望外层退出帮已经创建的任务清空状态。

**思考题**　如果里面的任务结束时直接把两个值都设成 None，外层请求还有日志要写，会怎样？

**参考答案**　外层会丢掉原编号。reset 用的是进入时保存的凭据，原来是什么就恢复成什么。

**可选练习**　把 B 改为 req-second，写出四条记录的两列编号，再对照[并发用例](../../backend/tests/unit/test_trace_context.py)里的 pair。

### 第十五课 · 日志里为什么没有密码

Vue 提交资料时，如果先复制 `{ ...form }` 再删除 password，新加的 backupPassword 很容易被一起提交。只组装 `{ nickname: form.nickname }` 就没有这个问题。Collector 的[启动日志](../../collector/__main__.py#L34-L39)也要从一堆输入里挑出允许打印的字段。

structlog 把一次日志调用整理成字典。下面的函数接收已经确定的服务名、级别和输入字典，输出一份只含四项的新字典。之后调用方才会补充可信编号并转成 JSON 或控制台文字。前端的例子只用来解释选字段，服务名和级别由后端控制。

**读源码**　[core/logging.py · _safe_record](../../backend/app/core/logging.py#L96-L109)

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

[测试](../../backend/tests/unit/test_safe_logging.py)用 `assert record == expected` 比较完整结果，多出敏感值或缺少定位字段都会失败。[当轮实测](../TEST_PLAN.md#日志字段过滤验证)为 10 条通过。

**思考题**　如果额外传入 operation="other"，输出操作名会被覆盖吗？

**参考答案**　不会。函数从 event 读取事件名，通过检查后使用局部变量 operation。输入字典中同名的 operation 没有被复制。

**可选练习**　假设在 backend 中记录 processor_started，预测哪一个条件会拒绝它。

### 第十六课 · 多一个字符，测试怎么发现错误

Vue 的输入框限制 64 个字符，你可能会测试第 65 个字符能不能输入。后端日志还要防一个更隐蔽的问题。若把过长编号切成 `rid[:64]`，它可能恰好等于另一次合法请求的编号。

测试的输入 `valid = "req-" + "a" * 60` 对应 JS 的 `"req-" + "a".repeat(60)`，一共 64 个字符。目标是正常编号完整保留，非法编号整个省略。这里绕过 HTTP 入口，直接把测试值放进日志上下文，因此不会触发第十三课的自动替换。

**读源码**　[test_safe_logging.py · test_request_id_is_kept_whole_or_omitted](../../backend/tests/unit/test_safe_logging.py#L221-L235)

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

**对照两次**　合法值简写为 A。传 A 时看到 A 和追踪编号。传 A 加 b 时只保留追踪编号。若误用切片，第二次又会出现 A，完整字段比较就会失败。代价是非法请求编号不能用于检索，需要依靠服务端追踪编号。见[输入边界实测](../TEST_PLAN.md#日志输入边界验证)。

**思考题**　只检查“输出里找不到完整的 65 字符编号”，能发现截短的错误吗？

**参考答案**　不能。截成 64 个字符后，原本 65 个字符的编号确实消失了。还要检查请求编号字段整体消失，同时确认其他合法字段仍在。

**可选练习**　把 `valid + "b"` 换成 `valid + "c"`，先预测会走哪个分支，再说说为什么。

### 第十七课 · Vue 收到的错误是怎么生成的

Vue 列表把页码传成了 `abc`。你想提示用户改页码，又想让同事能定位这次请求。FastAPI 的 [validation_error](../../backend/app/api/errors.py#L67) 已判断输入有误，把 400、错误码和安全文案交给下面的函数。它只负责把这些值和本次请求编号装成 HTTP 响应。

如果直接返回一个带 `error` 的普通字典，路由可能仍以 200 结束。Axios 默认会走成功分支，页面接着读列表，反而报“找不到数据”。反过来，只发 400，页面也不知道该显示什么。试着把状态码和正文分开看。

**读源码**　[api/errors.py · _error_response](../../backend/app/api/errors.py#L25-L39)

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

**跟一次请求**　[测试路由](../../backend/tests/unit/test_api_errors.py)要求 `page` 为整数。给它合法请求体和 `page=1`，校验通过就不会走这里。换成 `page=abc`，请求编号用 `req-demo-40`，返回 400。下面是前端教学示例，假设 Axios 使用默认状态判断。

```js
// 仅演示 catch 内的读取。断网时可能没有 response，?. 会让判断停下来。
const response = err.response
if (response?.status === 400 && response.data.error.code === 'VALIDATION_ERROR') {
  // 客服或开发者可以用这个编号排查，不必索要用户提交的原文。
  console.log(response.data.meta.requestId)
}
```

控制台会得到 `req-demo-40`。页面能看到“请求参数不符合要求”，看不到 `abc`。代价是用户有时只能得到通用提示。若后端返回的内容违反了自己声明的模型，[实测](../TEST_PLAN.md#管理接口错误验证)得到 500 和 `INTERNAL_ERROR`，输入正确的用户也可能遇到它。

**思考题**　页面收到 500 时，为什么不能一律提示“请修改页码”？

**参考答案**　500 说明服务端处理失败。改页码未必有用，应该保留请求编号，方便检查服务端。

**可选练习**　假设网络断开，预测示例里哪一步会停止。

### 第十八课 · 报错时还能保住正确的 400 吗

Vue 的设备表单希望把提示标到出错的输入框。用项目的[临时测试路由](../../backend/tests/unit/test_api_errors.py)演示，正式设备接口尚未实现。FastAPI 把一次请求的校验异常 `exc` 交给处理器。管理接口此时已经确定要返回 400，只剩下“能不能指出哪个字段错了”。

最直接的写法是把校验器给的第一条错误发回页面。它可能包含用户输入，还可能在读取错误列表时再次抛错，让 400 变成 500。这里像在 JS 中给一个可选步骤单独加 `try...catch`。允许公开的字段由后端决定，前端隐藏文字挡不住人查看网络响应。

**读源码**　[api/errors.py · validation_error](../../backend/app/api/errors.py#L70-L82)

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
        # 调用上一课的函数。return 表示构造好响应就结束本次处理。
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

[故障测试](../TEST_PLAN.md#过滤失败验证)还验证了故障解除后，下一次请求又能得到详情。代价是新字段要先登记，页面才能收到它的具体提示。

**思考题**　把同名字段放进查询参数，为什么不给设备类型输入框标红？

**参考答案**　请求体字段和查询参数可以同名。这里只确认过请求体顶层字段的含义，不能凭名字把另一个位置的错误指给它。

**可选练习**　把请求体改成空对象，预测是否会出现 not_in_enum。缺少字段和取值错误是两种原因。

### 第十九课 · 日志只写了一半，还要重试吗

假设后端已经准备把“保存成功”发给 Vue，顺手写一条运行日志供开发者排障。这时终端断开了。用户的保存已经完成，如果把日志异常当成保存失败，页面可能提示用户再提交一次。

这是教学场景。项目实际的 [500 处理函数](../../backend/app/api/errors.py#L50-L53)也要先尝试记录故障，再返回原本的错误。两条路径都需要同一条规则，普通运行日志尽力写出，写失败就计数。下面的函数接收已经过滤好的文本 `message`，返回 `None`，不决定业务结果。

**先猜一次重试的结果**　把一整条日志缩成教学字符串 `OK`。终端先收到了 `O`，写入就中断了。如果从头再发 `OK`，终端可能把两段连成 `OOK`。这叫短写，实际写出的字符少于预期。浏览器的 `console.log` 不告诉你写了几个字符，Python 文本流的 `write` 会返回这个数。

**读源码**　[core/logging.py · _write_line](../../backend/app/core/logging.py#L137-L151)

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

[实测](../TEST_PLAN.md#日志输出验证)用临时接口验证了成功仍返回 200，业务异常仍返回 500。代价是可能缺失记录或只剩半行。这里没有验证写入永远不返回的情况。

**思考题**　管理员重置密码时，如果强制审计写不进去，也能只计数再返回成功吗？

**参考答案**　不能。普通日志用于排障。强制审计是这项操作成功的条件，按 [ADR-005](../adr/ADR-005-account-lifecycle-and-audit.md) 的设计，应回滚未提交变更并返回 503。该业务路径仍待实现验证。

**可选练习**　假设 write 直接抛错，说出 flush 是否执行、计数增加几次，以及下一次调用能否进入。

---

### 第二十课 · 怎样告诉服务器启动失败又不泄露配置

你在 Vue 页面点刷新，浏览器提示连接失败。去看后端，终端里有一行 `backend: startup_failed`。这时连处理请求的应用都没启动成功，当然也收不到第十七课里的 HTTP 500 错误体。那这行字是谁写的？

**先认清消息发给谁**　Uvicorn 是运行 FastAPI 应用的服务器。它启动时会先问应用能否开始工作。应用在 [lifespan](../../backend/app/main.py#L52-L66) 里创建数据库引擎和 Redis 客户端。FastAPI 底层的 Starlette 会把结果打包成一条消息，交给服务器。两边约好的消息格式叫 ASGI，这里只看启停通知。

把它想成 Vue 子组件触发 `emit("failed", detail)`。父组件可以根据事件名决定停止下一步，还可能把 detail 打印出来。这里也有两部分，`type` 决定服务器怎么做，`message` 可能被打印。类比到此为止，ASGI 把两项放在同一个字典里，发送还要等待完成。

**让直观写法先跑一次**　假设测试把 Redis 地址写成 `sample/bad`。创建客户端时会抛错。你也许想，自己没写 `print(error)`，应该没问题。可是 Starlette 已经把调用堆栈整理成文字，放进失败消息。原样转发给 Uvicorn，终端就会打印这些文字。修复前的测试确实抓到了堆栈。其他配置错误还可能把输入值带出来。

[应用入口](../../backend/app/main.py#L82-L85)处理启停消息时换了发送函数。这里的 `lambda message: _send_lifespan(send, message)` 就像 JS 的 `message => forward(send, message)`。框架只传一条消息，函数还记着原来通往服务器的 `send`。下面的函数接收两者，负责转发一次，正常结束返回 `None`。

**读源码**　[main.py · _send_lifespan](../../backend/app/main.py#L69-L76)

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

**记住一点**　接收方要靠失败信号做决定，诊断文字可以换成安全的固定值。代价是排障时要自己检查地址格式。这个函数只管传给服务器的启停消息。更早的配置读取失败由[进程入口](../../backend/app/core/startup.py)处理，实际 HTTP 访问日志见下一课。见[本轮实测](../TEST_PLAN.md#独立进程启停验证)。

**思考题**　如果在启动失败的分支里直接 `return`，既不打印原文也不调用 `send`，会怎样？

**参考答案**　服务器收不到明确的失败信号。框架随后仍会抛出异常，当前测试使用的 Uvicorn 在强制启用生命周期时可能改走异常日志路径，再次打印堆栈。发送带固定说明的失败消息，才能让它按已知失败处理。

**可选练习**　把输入改为 `{"type": "lifespan.shutdown.failed", "message": "demo", "extra": 1}`，手写服务器收到的字典，检查是否还带有 `demo` 或 `extra`。

---

### 第二十一课 · 收到 200，为什么正文还会断

你在 Vue 里请求一份列表。执行 `const response = await fetch(url)` 后，`response.ok` 是 `true`。接着执行 `await response.json()`，页面却进入了 `catch`。如果后端同事在日志里也看见 200，谁能证明列表传完了？

**先拆开两次等待**　浏览器拿到响应头，就能知道状态码。只有读完正文，才能知道这次传输有没有完成，还要检查内容能否解析成 JSON。即使是 200，传输中断或内容格式错误都可能让第二次等待失败。本课只看传输中断。Vue 场景是教学示例，下面的实测直接收发 HTTP 字节。

**看看后端实际送了什么**　[测试路由](../../backend/tests/unit/test_uvicorn_http.py)先送出 200，再送出四个字节 `part`，准备生成下一块时抛了异常。客户端只拿到第一块，没有收到正常结束标记。假如我们看到 200 就打上“发送成功”，故障就被藏起来了。此时也不能再塞一份 500，前端正在等原来那份响应的下一段正文。

FastAPI 使用 ASGI 约定和 Uvicorn 交接数据。应用先交出一条 `http.response.start` 消息，里面有状态码和响应头。后面可以多次交出 `http.response.body` 消息。可以把它们想成不同种类的 JS 对象，靠 `type` 判断走哪条分支。它们留在服务端，浏览器拿到的是服务器转换后的 HTTP 字节。

[请求入口](../../backend/app/main.py#L106-L107)把下面这个函数交给框架。每次收到一条消息，它都要转交给原来的 `send`。它还负责在响应头上写入请求编号，并在服务器记录访问日志的那一刻提供安全信息。正常结束时不返回业务数据。

**读源码**　[main.py · _TracedFastAPI.__call__ 内的 send_with_id](../../backend/app/main.py#L92-L103)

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

**拿同一个请求做推演**　假设请求编号是 `req-stream`，先发 200，再发 `part`。测试路由没有登记为可打印模板，所以[临时上下文](../../backend/app/core/logging.py#L356-L366)给出的路由名是 `unmatched`。看见 `http_response_started`，只能确定服务器开始处理响应头。

- **正常结束的推演**　如果生成器正常结束，服务器再发分块结束标记，客户端读取文本得到 `part`。这里要用 `response.text()` 理解，因为这四个字节本身就不构成 JSON。
- **实际中断**　生成下一块时抛错。应用记录 `api_response_interrupted`，它与开始记录共享请求编号和追踪编号。测试核对仅有一个 HTTP 状态行、一块正文，没有正常结束标记。之后再访问健康探针仍能收到 200。见[本轮实测](../TEST_PLAN.md#http-输出验证)。

代价是需要按两个编号关联记录。普通日志可能丢失，没找到中断记录也无法证明浏览器收齐了内容。客户端要把读取正文这一步一起放进异常处理范围。

**思考题**　如果删掉分支里的 `return`，收到一条开始消息时会调用几次 `send`？这能解决正文中断吗？

**参考答案**　第一次发送成功后还会继续执行末尾的发送，总共尝试两次。服务器已经在等正文，重复发送响应头会违反消息顺序。要判断传输是否完成，应继续检查正文和结束标记。

**可选练习**　用纸写下“开始、第一块、下一块抛错”三个时刻，标出在哪个时刻能知道状态码，在哪个时刻才能确认这次中断。

---

### 第二十二课 · 密码里有 @，连接地址怎么拼

假设你在 MySQL 客户端里分别填了主机、用户名、密码和库名。换到 FastAPI 后，[init_engine](../../backend/app/core/db.py#L27-L42) 接收一个配置对象，创建数据库引擎时却只给 SQLAlchemy 一个地址。谁把这几格合成了一个字符串？密码里本来就有 `@`，程序怎么知道主机从哪儿开始？

**先试最直观的写法**　沿用[本轮单测](../../backend/tests/unit/test_dev_credentials.py#L26-L39)的合成数据。用户是 `reader`，密码是 `sample/app@:%`，主机是 `localhost`，端口是 `5432`，库名是 `example`。下面是手拼的教学反例，所有值都是虚构的。

```text
postgresql+asyncpg://reader:sample/app@:%@localhost:5432/example
```

人知道第二个 `@` 才是分界。SQLAlchemy 的地址解析函数 `make_url()` 读到第一个 `@` 就认为密码结束了。紧跟的冒号又表示端口开始。实际试了一下，它尝试把 `%@localhost:5432` 转为整数，抛出 `ValueError`。这时 PostgreSQL 还没接到请求，重置数据库密码解决不了解析问题。

**从 Vue 想起**　如果搜索词是 `A&B`，直接拼 `?q=A&B` 会把一个值拆开。你可以把原值交给 `URLSearchParams`，它知道哪个 `&` 属于数据。数据库地址也要区分数据与分隔符，但用户名、密码和主机各有位置，不能直接套查询参数的编码规则。

**读源码**　[config.py · Settings._application_database](../../backend/app/core/config.py#L110-L120)。创建 `Settings` 时，Pydantic 会在各字段读完后调用这个校验方法。这里只看分项配置通过前面检查后的路径。`self` 是正在检查的配置对象，局部变量 `password` 已取出原始应用密码。初始化和迁移账号另行配置。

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

**调试时看什么**　编码可以还原，不能保密。别把地址发到聊天或日志里。只用合成数据，先检查地址能否解析、字段是否相等，再查连接。分项输入省去了手动转义，但要求你分清输入约定。这里的 `APP_DB_PASSWORD` 填原值，直接提供完整 URL 时要按 URL 规则编码。此次[受控验证](../TEST_PLAN.md#开发凭证验证)没有连接真实数据库，无法证明这个角色能登录或拥有正确权限。

**思考题**　如果把原密码里的 `@` 手动换成 `%40`，再交给 `URL.create`，驱动最终拿到的是哪个值？

**参考答案**　它会把你输入的百分号也当作数据，字符串中这一段变成 `%2540`。解析一次后得到三个字符 `%40`，原来的单个 `@` 丢了。地址可以解析，密码却已经变了。

**可选练习**　只用上面的合成数据，想象把主机改成 `postgres`。先说出测试里哪一项预期要变，再看单测的 `host` 参数如何让同一段检查跑两次。

---

### 第二十三课 · 打印了版本号，为什么还是失败

你准备在本机启动 PostgreSQL 和 Redis。启动前，[dev.sh](../../scripts/dev.sh#L20-L38) 要确认两件事。电脑能找到 `docker` 这个命令吗？真正负责管理容器的后台程序能响应它吗？第一步就像确认电脑装了浏览器，第二步才是尝试访问服务。

**先看一次会误判的输出**　[测试替身](../../backend/tests/dev_docker_stub.py)启动一个真实的 Python 子进程，模拟工具先打印 `27.0`，再报告错误并以 `19` 退出。子进程就是当前程序另外启动、可以等它结束的程序。这里的 19 是我们给测试选的数字，没有对应某个 Docker 故障。

如果只检查输出有没有内容，`27.0` 看起来很正常，脚本会继续往下走。问题在于一个程序可以边工作边输出，直到最后才知道成败。它结束时还会交出一个整数，叫**退出码**。按这组命令的约定，0 表示成功，其他数字表示失败。

在 Vue 里用 `fetch` 时，读到响应正文也要检查 `response.ok`。这个类比只用来区分“收到了内容”和“请求成功”。HTTP 用 2xx 表示成功，命令行这里看的是 0。

**读源码**　[check_dev_tools.py · probe](../../scripts/check_dev_tools.py#L17-L27)。[main](../../scripts/check_dev_tools.py#L72-L85) 把临时目录和查询版本的参数传给 `probe`。它负责启动命令、等待结束，成功时把去掉首尾空白的输出以字节串交给调用者。下面是决定能不能拿到结果的部分。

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

**调试时分两层看**　看到 `stage=tools` 和退出码 3，可以先核对 Docker 是否运行、目标是否正确。保留原始状态数值能帮助定位，丢弃原始错误也会减少细节。[本轮验证](../TEST_PLAN.md#启动预检验证)用了受控命令，真实 Docker 兼容性仍待验。即使退出 0，输出内容也要单独检查，例如服务端版本不能为空。

**思考题**　如果删掉 `check=True`，不改其他代码，那个输出了 27.0、退出 19 的程序会让下一步执行吗？

**参考答案**　会。默认情况下 `run` 仍返回结果对象，19 存在 `result.returncode` 里。当前函数只取 `stdout`，调用者看到非空版本号就会继续检查 Compose。

**可选练习**　把成功对照改成“退出 0，版本号为空”，猜脚本会在哪里停。再看[测试中名为 empty 的用例](../../backend/tests/unit/test_dev_preflight.py)，核对原因和调用次数。

---

### 第二十四课 · unhealthy 里也有 healthy，怎么判断服务能用

你在开发电脑上启动 PostgreSQL 和 Redis。Docker 说容器已经启动，这时可以让后端连上去吗？想象刚运行 `npm run dev`，终端进程已经出现，页面却还在编译。数据库也可能需要先完成初始化。我们得分别知道进程是否运行、容器自己的检查是否通过。

**先看一次误报**　上版脚本把所有包含 `healthy` 的行过滤掉，剩下零行就提示健康。用 Vue 里熟悉的 JS 写出同一个判断，下面是教学反例。

```js
const checks = ['healthy', 'unhealthy']
const problems = checks.filter(value => !value.includes('healthy'))
console.log(problems.length) // 0
```

`includes` 判断的是一段文字是否出现过。Redis 的 `unhealthy` 包含这七个字母，于是异常被过滤了。还有一处容易漏掉。即使把判断改成严格相等，如果查询结果里只有一条健康的 PostgreSQL，过滤后也没有异常行。Redis 可能根本没出现在结果里。

**谁在调用**　[等待函数](../../scripts/check_dev_health.py#L129-L150)查询 Docker，把输出和本次要求的服务名交给 `snapshot`。默认要求 `postgres` 和 `redis`。下面进入循环的后半段，每个 `row` 都是描述一个容器的 Python 字典，类似 JS 对象。函数前面已经排除了无关服务，检查项目名、容器名、重复项，并把服务名和容器编号存入 `containers`。每次查询都重新从空字典和 `waiting = False` 开始。

**读源码**　[check_dev_health.py · snapshot](../../scripts/check_dev_health.py#L77-L89)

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

**跟一次真实测试里的顺序**　[成功用例](../../backend/tests/unit/test_dev_health.py#L157-L162)让 PostgreSQL 先健康，Redis 仍是 `running + starting`。第一次查齐两个服务，返回的等待标记是 `True`。模拟时钟走过 2 秒，第二次两项都健康，返回 `False`。脚本立即再查一次，确认容器编号没变且仍然健康，才报告通过。

**再走一次失败路径**　还是这两项，第二次让 Redis 返回 `running + unhealthy`。它跳过 `starting` 分支，进入 `elif`，抛出异常。脚本报告 `service=redis reason=not_healthy`，退出码是 6。若第二次连 Redis 那行都没有，则是 `missing_service`。这两个原因能帮助你区分“查到了但异常”和“没查到”。

代价是成功前要多查一次。即使两次都通过，也不能保证下一刻不会故障，更不能证明应用密码正确。[本轮测试](../TEST_PLAN.md#容器健康验证)使用模拟状态，真实 Docker 和 API 就绪仍需单独验证。

**思考题**　第一条记录是 Redis 正在启动，第二条是 PostgreSQL 已退出。如果把 `waiting = True` 换成直接返回“请等待”，会发生什么？

**参考答案**　函数会提前结束，第二条记录根本没被检查。脚本会反复等待，掩盖 PostgreSQL 已退出的故障。保留标记并继续检查，才能在同一轮立即停止。

**可选练习**　把两条记录的顺序颠倒，分别写下谁先触发异常，以及最终的退出码。

---

### 第二十五课 · 收到 200，后端就准备好了吗

你打开 Vue 管理台，页面能加载，第一次请求用户列表却失败了。假设后端进程已经运行，但它连接 PostgreSQL 时密码不对。上节课查到的容器健康，并不能回答“这个后端现在能用自己的账号访问数据库吗”。

这就是 [FastAPI 的 /readyz](../../backend/app/api/health.py#L33-L49) 要回答的问题。它让应用自己检查 PostgreSQL 和 Redis。今天只学一件事，**把 HTTP 状态码和响应正文放在一起判断**。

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

**谁在判断**　运行 `dev.sh --with-api` 时，脚本先检查容器，再在本次后端容器内调用 [probe](../../scripts/probe_dev_ready.py#L39-L62)。它请求 `/readyz`，把 HTTP 状态码和正文交给 `classify`。下方代码开始前，程序已经把 JSON 解成 Python 字典，并确认恰好有两项依赖。`status` 是 HTTP 数字，`payload["status"]` 是正文里的字符串，`checks` 就是上面的 `dependencies`。

**读源码**　[probe_dev_ready.py · classify](../../scripts/probe_dev_ready.py#L22-L36)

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

代价是接口若要增加字段，探测程序也得跟着更新。容器内检查还不能证明浏览器经过 Vite 代理能访问服务。[本轮测试](../TEST_PLAN.md#分阶段启动验证)用进程内 FastAPI 响应和受控命令验证判断逻辑，真实部署另验。

**思考题**　如果 PostgreSQL 和 Redis 都返回 `true`，正文写着 `ready`，HTTP 却是 503，程序会等待重试吗？

**参考答案**　不会。两项都正常，`not ready` 为假，正文也没有声明 `not_ready`。这组结果违反接口约定，应该先查为什么状态码和正文不一致。

**可选练习**　只把示例中的 `false` 改成数字 `0`，沿代码找出最先拒绝它的判断。

---

### 第二十六课 · 启动到一半按了 Ctrl+C，重来会怎样

**这节课只学一件事**　看懂脚本怎样判断重试时还需要启动谁。读完后，给你一份容器状态，你应该能猜出下一条命令，以及什么情况下根本不该执行它。

你在 Vue 里点了“提交”，等了几秒关掉页面。重新打开时，你会先查订单是否已经创建。因为浏览器没等到响应，服务器也可能已经把订单写进 MySQL。开发启动也有这个问题。你按 Ctrl+C 结束了眼前的脚本，负责创建容器的 Docker 后台程序可能已经完成了一部分工作。两者相似之处是都得重新查状态。这里判断的是本机容器，不能把这段代码拿去保证订单不会重复扣款。

**先认清三个东西**　镜像像打包好的程序。容器是按镜像创建的一个实例，创建完成后可以还没运行。数据卷是单独保存文件的地方，例如 PostgreSQL 的数据目录。即使关掉容器，卷仍可能保留。重试时删除旧卷，可能把你已经录入的记录一起删掉。

**把问题缩小到两个服务**　你在仓库根目录运行 `./scripts/dev.sh`。[入口](../../scripts/dev.sh)调用 `start(False)`，表示只要求 PostgreSQL 和 Redis。两只容器都已创建，PostgreSQL 刚启动，你就按了 Ctrl+C。第一次脚本返回 130。第二次运行时，脚本重新查询 Docker。下面是[中断重试用例](../../backend/tests/unit/test_dev_resources.py)中 `start` 这一组数据的简写，真实 ID 长 64 位。

```python
# 教学示例。括号里依次是容器 ID 和状态。
services = ("postgres", "redis")
known = {"postgres": ("A", "running"), "redis": ("C", "created")}
```

**直觉会在哪儿出错**　如果写成“两个名字都存在，直接等健康”，C 虽然存在，里面的 Redis 却还没运行，等多久也不行。如果一律按名字启动，检查完后名叫 `secdata-redis` 的容器被换成了别的实例 D，命令就可能发给 D。程序需要先确认归属，再针对核准的那个实例补启动。

**谁准备了输入**　[资源检查器](../../scripts/check_dev_resources.py)查工作区标签、配置、卷、网络和端口。比如它发现另一个容器也在用 Redis 的卷，就返回冲突，外层退出 8。下面这段根本不会运行。检查通过后，缺失的容器先创建再检查，因此这一段可以直接按名字查 `known`。

**读源码**　[start_dev.py · start](../../scripts/start_dev.py#L137-L146)。输入是本阶段的服务名、已核准状态及截止时间。它负责补启动和核对健康，全部阶段通过后外层才返回 0。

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

**代价和边界**　重查需要多跑几条命令，仍然不能阻止别人同时操作 Docker。完整 ID 能避免按旧名字启动新实例，不能保证服务一直健康。这里的[实测记录](../TEST_PLAN.md#资源与中断验证)使用了模拟的 Docker，真实卷中的数据能否完整保留还要在隔离环境复验。

**思考题**　假如 Redis 的启动命令已经成功，脚本却在改写 `known` 之前被中断。再运行一次，还会发 `docker start C` 吗？

**参考答案**　取决于重查结果。若 C 已运行且归属匹配，就跳过启动，继续核对健康。若它已经退出，核实通过后才补启动。若卷被别人占用，就停止。上一次 Python 进程里的字典已经消失。

**可选练习**　把示例里 A 的状态改成 `exited`，C 改成 `running`，在纸上写出唯一的启动命令，再写出仍要检查健康的两个服务名。

---

### 第二十七课 · Docker 有版本号，为什么启动不了

**今天只学一件事**　区分“电脑能运行一条命令”和“后台能完成这条命令要求的工作”。看完后，你能解释为什么本轮能检查配置，却没有启动 PostgreSQL 和 Redis。预计 10 分钟，不需要你改系统设置。

**从一次 Vue 开发说起**　你刚接手一个前端项目。敲 `npm --version`，终端显示版本号。浏览器访问 5173 却连不上。你会先看运行 Vite 的终端还在不在。npm 能运行，只能证明管理工具在这台电脑上能用。它不会因为你查版本就自动把网页跑起来。

本轮也出现了看上去矛盾的两条结果。Docker 客户端报告版本 `29.10.2`，项目预检却提示 `daemon_unavailable`。要看懂它们，先认识三个角色。

- **Docker CLI** 是你在终端输入的 `docker` 命令。它能自己回答“我是什么版本”。
- **Compose** 是帮助你读懂项目编排文件的工具。编排文件列出要跑哪些服务、用什么镜像、用哪些端口和数据卷。检查必填项时，Compose 在本机读文件就能发现缺值。
- **Docker Engine** 是真正管理容器的后台程序。提示里的 `daemon` 就是常驻后台、等待命令的程序。要创建并运行一个容器，客户端必须能联系到它。

类比到这里就够了。Vite 服务的是网页开发，Docker 引擎管理的是容器。这里还多了一层，本次安装选用 WSL2 作为运行 Linux 容器的环境。Windows 得能启动轻量虚拟机。更新 WSL 内核解决了文件缺失，但没有改变本机这次启动时关闭虚拟机监控程序的设置。

**如果只查客户端会怎样**　假设启动脚本只运行 `docker --version`，看到 29.10.2 就打印“可以启动”。此时即使你还没打开 Docker Desktop，判断也能通过。你会把排查重点放到数据库账号或项目配置上，实际上还没有任何数据库容器收到请求。

**谁调用，输出给谁**　[dev.sh](../../scripts/dev.sh)在读取项目配置前调用下面的工具检查。它没有业务参数，检查成功返回退出码 0，明确的工具故障返回 3。第 23 课讲了怎样识别命令失败，这一课关注要向谁提问。

**读源码**　[check_dev_tools.py · main](../../scripts/check_dev_tools.py#L72-L84)。这是本轮实际执行的预检片段，错误处理在紧接着的 `except` 中。

```python
# def 定义函数，空括号表示不要求传入参数。-> int 提示调用者会得到一个整数。
def main() -> int:
    # 记录起点，失败时用下一个读数减去它，得到耗时。这个数字不是日期。
    started = monotonic()
    # 先设好这一关的失败原因。下面的命令一旦抛出异常，外层就能按这个原因报告。
    reason = "daemon_unavailable"
    # try 让下面的失败跳转到后面的异常处理。出错后的下一行不会照常执行。
    try:
        # 新建临时目录，tmp 是路径字符串。离开 with 时自动清理，发生异常也一样。
        with TemporaryDirectory() as tmp:
            # 把路径转换为 Path 对象。后续命令会在这个目录中运行，避免读到开发配置。
            directory = Path(tmp)
            # probe 会在参数前加 docker。version 不带双横线，要求返回服务端版本。
            # {{.Server.Version}} 是 Docker 的输出模板，指定只取服务端版本字段。
            # probe 成功返回去掉首尾空白的字节串。空串为假，not 把它变成真。
            if not probe(directory, "version", "--format", "{{.Server.Version}}"):
                # 即使命令退出正常，空结果也不能证明引擎在线。抛错后走统一报告分支。
                raise ValueError
            # 只有上一步成功且输出非空，才把下一关的失败原因改为插件不可用。
            reason = "compose_unavailable"
            # 询问 Compose 自己的版本。--short 让它只返回简短的版本信息。
            if not probe(directory, "compose", "version", "--short"):
                # 插件没有给出有效的非空结果，也不能继续。
                raise ValueError
            # 有版本号之后还要检查它能不能处理项目需要的参数。
            reason = "compose_capability"
            # 用临时配置验证多文件、配置展开及服务查询等能力。正常结束返回 None。
            check_compose(directory)
```

**把同一台机器的结果走两遍**

1. **本轮实际失败**　客户端为 29.10.2。第一次 `probe` 问服务端，命令以 1 退出。第 23 课讲过的 `check=True` 使它直接抛异常，连判断空字符串那一步都没走到。此时 `reason` 仍为 `daemon_unavailable`，工具检查最终退出 3。这个结果只说明该目标不可达，单靠它不能断定是哪个系统设置导致的。
2. **成功路径推演**　仍用同一个客户端。假设引擎已经能响应，返回非空版本，接着 Compose 返回 `5.8.1`，临时配置和服务查询也全部通过。函数才会返回 0，入口接下来可以检查项目配置。这里的成功是推演，本轮只单独验证了 Compose 版本和离线配置。多做这些检查会多执行几条命令，换来的是能定位失败发生在哪一步。

**本轮可查证的结果**　实际 Compose 能拒绝空密码，项目校验器也拦下了非空占位符。没有运行任何项目容器。40 项数据库测试用的是独立的 Windows PostgreSQL 临时实例，走的是另一条路径，见[运行记录](../TEST_PLAN.md#第五十轮环境预检)。

**思考题**　同学发来一张截图，上面有 `Docker version 29.10.2` 和 `Compose 5.8.1`。你还需要哪一个结果，才能判断客户端现在能联系到引擎？

**参考答案**　先确认目标是获准的本地环境，再看 `docker version --format "{{.Server.Version}}"` 是否以 0 退出且返回非空的服务端版本。这只能证明检查当时能联系到引擎。数据库是否健康要看容器状态，应用有没有准备好还要看 `/readyz`。

**可选练习**　如果第一次查询成功，第二次返回空串，纸上写出抛异常时 `reason` 的值。再说说该优先检查客户端插件还是数据库密码。

---

### 第二十八课 · 第一张表为什么接在 0001 后面

**场景**　下一步要把登录用户和租户存进 PostgreSQL。你熟悉 MySQL 的 `CREATE TABLE`，现在想象两台机器。一台刚装好，另一台上周已运行过项目的第一份数据库变更脚本。怎样让两台机器最后拥有相同的表？

**一个会失败的办法**　直接打开旧脚本 `0001` 补上建表语句。新机器第一次执行能建表，旧机器却可能仍是空的。原因是 Alembic 这个数据库迁移工具按修订号判断还要执行什么。旧机器的版本表已经记着 `0001`，修改文件内容不会自动生成下一次升级。

**读源码**　[0001_baseline.py · 版本声明与 upgrade](../../backend/migrations/versions/0001_baseline.py#L20-L28)。下面是仓库现有代码。Alembic 读取版本关系，再按数据库当前版本和目标版本选择升级步骤。可以把它类比成前端路由根据当前位置选择下一站。区别是迁移会改变数据库，刷新页面无法重置这些变化。

```python
# 冒号后是 Python 类型提示。revision 保存字符串 "0001"，前面的 0 不会被去掉。
revision: str = "0001"
# str | None 表示可以是字符串，也可以没有值。这里没有上一版，这是版本链的起点。
down_revision: str | None = None
# 这一版没有单独的分支标签。Sequence[str] 表示按顺序存放多个字符串。
branch_labels: str | Sequence[str] | None = None
# 除了上一版关系，这里也没有依赖其他修订。
depends_on: str | Sequence[str] | None = None


# Alembic 需要升级到这一版时调用这个无参函数。-> None 表示不返回业务数据。
def upgrade() -> None:
    # 有意为空：P0 无业务表。
    # pass 是合法的空操作。函数不建表，版本记录由 Alembic 在函数外维护。
    pass
```

**同一组数据再走一次**　假设后续新增修订 B，声明它的上一版是 `0001`，并在 B 中建立用户表和租户表。B 只是教学代号，本轮没有创建迁移。新机器依次执行 `0001 → B`，旧机器从 `0001` 执行 B。最后两边都应该有这两张表。验证时还要查真实表结构、唯一约束和非法写入的结果。只看版本号，仍可能漏掉手动改表造成的差异。

**思考题**　两台机器都显示版本为 `0001`，可以认定它们都有用户表吗？

**参考答案**　不可以。仓库里的 `0001` 从未创建业务表。如果一台机器有用户表，先核对目标数据库、修订链和实际结构，查明差异后再处理。不要直接修改版本记录。

**可选练习**　画出两台机器升级到 B 的路径，标出哪一步真正执行建表。等业务迁移写好，再对照它的 `upgrade()` 检查你的判断。

---

## 写作规则

- **一个主题一篇**，文件名 `NNN-短横线主题.md`（如 `002-redis-streams-reliability.md`）。
- 每个模块完成时用下面八问检查覆盖范围。可以按场景组织章节，保留证据和有效链接。每轮短导读可引用同一篇笔记，无需重复新建。
- 先交代调用场景、输入和输出，再用反例解释选择。未实现的部分只写设计推演与待验证点，教学示例和历史结果分别标明。
- 说明方案取舍时，写出采用方案和备选方案各自的代价。

### 模板

```markdown
# NNN 主题

> 文档版本：V1.0
> 文档状态：设计草案（未实现）
> 最后更新：YYYY-MM-DD
> 上级索引：[学习笔记](README.md)
> 关联代码：路径（未实现则写“计划路径”）
> 关联文档：ARCHITECTURE §x / DATA_MODEL 表名

## 1. 这个技术解决什么问题
## 2. 为什么本项目需要它（不用行不行）
## 3. 替代方案与放弃原因
## 4. 当前实现的关键位置（文件 + 关键函数）
## 5. 失败场景（会怎么坏，坏的时候能看到什么）
## 6. 如何测试（对应 TEST_PLAN 用例 ID）
## 7. 当前限制（诚实写，包括做不到的承诺）
## 8. 数据量/规模扩大后的演进方向
```

---

## 索引

| 编号 | 主题 | 状态 | 对应阶段 |
|---|---|---|---|
| [001](001-asyncio-tcp-framing.md) | asyncio 与 TCP 字节流 framing | 设计意图（未实现） | P3 |
| [002](002-redis-streams-reliability.md) | Redis Streams 可靠性：消费组、ACK、Pending、补偿 | 设计意图（未实现） | P5 |
| [003](003-parser-template-versioning.md) | 解析模板版本化与可追溯性 · [一条日志用哪一版](003-parser-template-versioning.md#一条日志用哪一版) | 设计意图（未实现） | P4、P5 |
| [004](004-refresh-token-rotation.md) | Refresh Token 轮转与撤销（含重放检测、Cookie 与 CSRF） | 设计意图（未实现） | P1 |
| 005 | 多租户隔离的三道防线 | 计划中 | P1 |
| 006 | 错误分类：可恢复 vs 不可恢复 | 计划中 | P5 |
| 007 | 背压与有界队列 | 计划中 | P3 |
| 008 | 质量指标的口径设计（分母陷阱） | 计划中 | P7 |
| [009](009-postgresql-indexes-and-partitioning.md) | PostgreSQL 索引与分区演进，含事件分页思考题与答案 | 设计草案（未实现） | P3–P8 |

> 阶段收尾按实际完成度更新笔记状态、代码路径及验证记录。未实现或未实测的分支保留原标记并注明原因。

## 变更记录

- 2026-12-27 · V1.35 · 第二十八课从现有空基线解释增量迁移，部署实操随 P8 安排。
- 2026-12-27 · V1.34 · 第 27 课用真实预检失败解释客户端、Compose 和 Docker 引擎的分工。
- 2026-12-27 · V1.33 · 第二十六课讲中断后如何按当前状态只补启动未运行的容器。
- 2026-12-27 · V1.32 · 第二十五课对照 HTTP 状态和依赖详情判断应用就绪，更新第二十四课源码入口。
- 2026-12-27 · V1.31 · 第二十四课通过 Redis 和 PostgreSQL 说明怎样核对容器健康与服务缺项。
- 2026-12-27 · V1.30 · 第二十三课讲解命令输出和退出码，校正第二十二课的测试位置。
- 2026-12-26 · V1.29 · 第二十二课用同一个密码比较手拼地址和按字段构造地址，校正第一课的源码位置。
- 2026-12-26 · V1.28 · 第二十一课从 fetch 的两次等待讲解响应中断，更新本轮移动的源码位置。
- 2026-12-24 · V1.27 · 第二十课讲解后端怎样安全报告启停失败，更新第十三至十五课的调用位置。
- 2026-12-24 · V1.26 · 重写全部 19 课及五篇专题，增加按问题选课入口。教学注释放到对应语句上方。
- 2026-12-24 · V1.25 · 第十九课讲解部分写入与失败后的清理，校正第十四、十五课行号。
- 2026-12-22 · V1.24 · 第十八课讲解可选详情失败时保留原状态码，更新第十五至十七课的源码与说明。
- 2026-12-22 · V1.23 · 第十七课从 Axios 错误响应理解 FastAPI 返回值，更新第十五、十六课源码位置。
- 2026-12-22 · V1.22 · 第十六课用请求编号讲解长度边界和整项丢弃的断言。
- 2026-12-22 · V1.21 · 第十五课从 Vue 表单举例，逐行讲解日志如何筛选安全字段。
- 2026-12-22 · V1.20 · 统一每轮导读时间，增加源码逐行讲解和数据跟踪要求。
- 2026-12-22 · V1.19 · 更新第十三课的 HTTP 入口，第十四课逐行讲解请求追踪和恢复。
- 2026-12-20 · V1.18 · 第十三课从 Axios 响应头理解请求 ID。
- 2026-12-20 · V1.17 · 第十二课从一次 GET 请求理解存活和就绪。
- 2026-12-20 · V1.16 · 第十一课用就绪探针区分行覆盖率和行为验证。
- 2026-12-20 · V1.15 · 第十课用删除请求断连解释为什么要复核实际结果。
- 2026-12-19 · V1.14 · 第九课解释主键唯一的范围和独立标记的作用。
- 2026-12-19 · V1.13 · 第八课解释主键竞争时的等待和超时回滚。
- 2026-12-19 · V1.12 · 第七课用列表刷新解释跨连接提交可见性。
- 2026-12-19 · V1.11 · 第六课用两个请求解释回滚范围与未提交写入。
- 2026-12-19 · V1.10 · 增加第五课，解释捕获异常与回滚到保存点的区别。
- 2026-12-18 · V1.9 · 解释会话提交与外层事务的边界。
- 2026-12-18 · V1.8 · 从 InnoDB 事务讲解 PostgreSQL 外层回滚。
- 2026-12-18 · V1.7 · 增加连接池重建后复核目标的例子。
- 2026-12-18 · V1.6 · 把第一课示例换成探活夹具、失败路径与实测记录。

- 2026-12-16 · V1.5 · 增加分阶段学习指导和测试目标保护示例，区分每轮导读与模块笔记。
- 2026-12-16 · V1.4 · DEC-027 补充笔记 003 的领取与重试示例入口。
- 2026-12-15 · V1.3 · DEC-026 登记笔记 009，补齐索引头部。
