# P0.6 开发准备 / 请求事务与回滚

> 文档版本：V1.1
> 文档状态：部分实现
> 最后更新：2026-12-28
> 上级索引：[学习地图](../README.md)　｜　[开发计划 · P0.6-06-A](../../DEVELOPMENT_PLAN.md#p06-基线整改与开发准备)

测试写入了几行数据，下一条测试还能看到吗？这里用模式 A，由测试控制最外层事务，请求在里面使用保存点。

```mermaid
flowchart TD
    outer["测试开启外层事务，写入 1"] --> save["请求建立保存点，写入 2"]
    save --> commit["请求调用 commit，释放保存点"]
    commit --> view["同一连接可见 0、1、2"]
    view --> undo["测试回滚外层事务"]
    undo --> other["换连接复查，只剩原有的 0"]
```

**按问题选读**　[怎样用 MySQL 经验理解 PostgreSQL 回滚](002-transaction-rollback.md#怎样用-mysql-经验理解-postgresql-回滚) · [调用两次 commit 后谁能看到数据](002-transaction-rollback.md#调用两次-commit-后谁能看到数据) · [捕获异常后，为什么还要回滚](002-transaction-rollback.md#捕获异常后为什么还要回滚) · [为什么回滚后还要换连接检查](002-transaction-rollback.md#为什么回滚后还要换连接检查)

## 怎样用 MySQL 经验理解 PostgreSQL 回滚

**P0.6-06-A · 测试 · 独立 PostgreSQL 实测**　[TC-DB-003](../../TEST_PLAN.md#81-后端pytest)　｜　原第 3 课

一个 FastAPI 测试向隔离库的 sample 测试表写了数据，下一条测试希望看到原来的样子。可以把模式 A 想成 MySQL InnoDB 的 `START TRANSACTION` 配合 `ROLLBACK`。[夹具](../../../backend/tests/pg_transaction.py)先在外层开启事务，临时接口通过同一连接写入，退出时夹具负责回滚。

只看请求返回 200，无法证明已经清理。甚至只看接口写入的那一条消失，也可能是请求自己清掉了。测试因此放了三个数字。原有的 0、请求前写的 1、请求内写的 2。输入是正常返回或故意抛错两种场景，目标是退出后从独立连接只读到 0。

**读源码**　[test_pg_transaction.py · test_rollback_on_exit](../../../backend/tests/integration/test_pg_transaction.py#L77-L83)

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

**跟着数字走**　请求内的列表从 `[0,1]` 变成 `[0,1,2]`。一个分支成功返回，另一个在写入后抛错，两次退出后都读到 `[0]`。[实测记录](../../TEST_PLAN.md#81-后端pytest)覆盖两条路径。代价是要额外开连接核对，而且这套回滚只能管理加入外层事务的写入。

**思考题**　如果只在请求中写入 `2`，退出后它消失了，能证明外层事务回滚了吗？

**参考答案**　不能。请求会话关闭时就可能撤销自己的写入。所以还要在请求的保存点之前写入 `1`，检查它也消失，同时确认原有的 `0` 还在。

**可选练习**　找出验证新连接的断言。答案是比较两次 `pg_backend_pid()` 的结果，当时两次连接由不同的 PostgreSQL 后端进程处理。

---

## 调用两次 commit 后谁能看到数据

**P0.6-06-A · 测试 · 独立 PostgreSQL 实测**　[TC-DB-004](../../TEST_PLAN.md#81-后端pytest)　｜　原第 4 课

接口保存两次，每次都执行 `commit()`。如果测试只在最后调用一次回滚，普通数据库连接上已提交的数据会留下。为什么这里能清掉？

[模式 A](../../../backend/tests/pg_transaction.py)把会话绑到已有外层事务，设置 `join_transaction_mode="create_savepoint"`。保存点是事务里的局部回退位置。像在 MySQL 里释放一个保存点，外层事务还在。下面是临时路由循环的内部，输入依次为标记 1、2，每次都要比较写入者和旁观者的结果。

**读源码**　[test_pg_transaction.py · test_session_commits_preserve_outer_transaction](../../../backend/tests/integration/test_pg_transaction.py#L104-L115)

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

**两次提交**　第一次写入者读到 `[0,1]`，第二次读到 `[0,1,2]`，两次旁观者都只读到 `[0]`。如果外层事务被提交，编号或活跃状态会改变，旁观者也可能读到新行。这套测试能检验回滚隔离，真正的提交可见性需要[模式 B 的独立观察连接](003-commit-and-concurrency.md#自己查到了记录另一条连接也能查到吗)。见 [TC-DB-004](../../TEST_PLAN.md#81-后端pytest)。

**思考题**　能由此推断普通接口提交后也能回滚吗？

**参考答案**　不能。普通会话如果自行管理最外层事务，成功提交就已生效。之后的回滚无法撤销这次提交。

**可选练习**　找到验证两次提交仍属于同一个数据库事务的断言。答案是 `assert await writer.scalar(xid) == outer_xid`。

---

## 捕获异常后，为什么还要回滚

**P0.6-06-A · 测试 · 独立 PostgreSQL 实测**　[TC-DB-005](../../TEST_PLAN.md#81-后端pytest)　｜　原第 5 课

一次保存想插入两条记录。第一条成功，第二条撞了主键。习惯了 JS 的 `catch`，很容易捕获错误后马上刷新列表。可 Python 能继续执行，不代表 PostgreSQL 也愿意接受下一条查询。

在 [模式 A](../../../backend/tests/pg_transaction.py) 中，保存点之前已有 `[0,1]`，之后成功写了 2。测试故意再写 1，目标是恢复会话、保留外层事务，验证恢复后还可以继续写。

**读源码**　[test_pg_transaction.py · test_savepoint_rollback_recovers_after_duplicate_key](../../../backend/tests/integration/test_pg_transaction.py#L151-L164)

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

**恢复后**　从 `[0,1,2]` 出发，重复 1 得到 `23505`，直接查得到 `25P02`，回滚后是 `[0,1]`。再写 3 成功，变成 `[0,1,3]`。代价是同一保存点内的成功写入也被撤销。这里只解释 PostgreSQL 这条路径，不能推断每种 MySQL 错误都会产生相同行为。见 [TC-DB-005](../../TEST_PLAN.md#81-后端pytest)。

**思考题**　执行 `session.rollback()` 后，为什么 `1` 还在，`2` 却消失了？

**参考答案**　[测试夹具](../../../backend/tests/pg_transaction.py)让请求会话通过保存点加入外层事务。回滚会撤销保存点之后的全部写入，包括之前成功写入的 `2`。外层写入的 `1` 得以保留，同一会话又能写入 `3`。

**可选练习**　预测测试退出后新连接能看到哪些记录。答案是只有基线 `0`，因为夹具最后还会回滚整个外层事务。

---

## 为什么回滚后还要换连接检查

**P0.6-06-A · 测试 · 独立 PostgreSQL 实测**　[TC-DB-006](../../TEST_PLAN.md#81-后端pytest)　｜　原第 6 课

在 Vue 的两个标签页里同时保存，撤销 A 页的编辑并不会撤销 B 页发出的请求。同理，测试夹具只管自己的事务。A 用夹具的连接 `writer`，B 另开 `bypass`。测试目标是判断这座临时库还能不能安全交给下一例。

直觉上，回滚后查到基线 `[0]` 就算干净。但 B 如果已经插入 2，尚未提交，A 仍能读到 `[0]`。所以[夹具](../../../backend/tests/pg_transaction.py)还要检查表上是否有其他写事务。

**读源码**　[test_pg_transaction.py · test_pending_writer_disables_database](../../../backend/tests/integration/test_pg_transaction.py#L256-L266)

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

**分三种时刻看**　没有越界时，夹具回滚且核验通过，基线仍是 `[0]`。B 已提交时，A 回滚后新连接看到 `[0,2]`。B 未提交时，新连接可能只见 `[0]`，却仍有写锁。后两种都会停用测试库，代价是得换隔离环境。见 [TC-DB-006](../../TEST_PLAN.md#81-后端pytest)。

**思考题**　如果 B 还没提交，新连接只查到原来的 `0`，可以把库交给下一条测试吗？

**参考答案**　不能。B 随后提交就可能影响下一条测试。[夹具](../../../backend/tests/pg_transaction.py)会先查这张表是否还留有写锁，再查已经提交的数据。发现异常就停用这个测试库。

**可选练习**　找出 B 写完还没提交时两条连接各自读到的值。答案在 `test_pending_writer_disables_database`，B 看到 `[0, 2]`，A 只看到 `[0]`。

## 变更记录

- 2026-12-28 · V1.1 · 图解模式 A 的两层事务。

- 2026-12-27 · V1.0 · 从原学习目录按模块整理，沿用原课的源码和验证记录。
