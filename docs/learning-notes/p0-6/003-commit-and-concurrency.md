# P0.6 开发准备 / 真实提交与并发

> 文档版本：V1.1
> 文档状态：部分实现
> 最后更新：2026-12-28
> 上级索引：[学习地图](../README.md)　｜　[开发计划 · P0.6-06-A](../../DEVELOPMENT_PLAN.md#p06-基线整改与开发准备)

想验证另一个请求能读到什么，就要让写入真正提交。模式 B 给每个用例一套独立环境。先看共享一张表时的争用，再看两个进程各用一个实例时的差别。

```mermaid
flowchart TD
    start["原来只有 0"] --> a["连接 A 写入 1"]
    start --> b["连接 B 写入 2"]
    a -->|"提交"| c["连接 C 重新查询，看到 0、1"]
    b -->|"仍未提交"| c
    c --> rollback["B 回滚，C 再查仍是 0、1"]
```

**按问题选读**　[自己查到了记录，另一条连接也能查到吗](003-commit-and-concurrency.md#自己查到了记录另一条连接也能查到吗) · [查不到记录，为什么插入还要等](003-commit-and-concurrency.md#查不到记录为什么插入还要等) · [为什么两个进程都能插入主键 1](003-commit-and-concurrency.md#为什么两个进程都能插入主键-1) · [删除临时库时断线，怎么判断是否成功](003-commit-and-concurrency.md#删除临时库时断线怎么判断是否成功)

## 自己查到了记录，另一条连接也能查到吗

**P0.6-06-A · 测试 · 独立 PostgreSQL 实测**　[TC-DB-007](../../TEST_PLAN.md#81-后端pytest)　｜　原第 7 课

Vue 的保存请求显示成功，刷新列表却没变化。只在处理保存的那个连接里执行一次 SELECT，无法证明另一个请求读得到新记录。模式 B 用三条独立连接，A 写 1、B 写 2、C 模拟刷新。A 最终提交，B 最终回滚。

提交前，A 看见 `[0,1]`，B 看见 `[0,2]`。下面定义一个观察函数，输入是这次期望看到的编号列表。它检查真实查询结果，再返回观察事务自己的编号。

**读源码**　[test_pg_commit.py · test_commit_and_rollback_visibility](../../../backend/tests/integration/test_pg_commit.py#L64-L76)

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

**可选练习**　把顺序改成 B 先回滚，预测中途刷新时的结果。答案是 `[0]`，此时 A 还没提交。可以对照[两组实测](../../TEST_PLAN.md#81-后端pytest)。

---

## 查不到记录，为什么插入还要等

**P0.6-06-A · 测试 · 独立 PostgreSQL 实测**　[TC-DB-008](../../TEST_PLAN.md#81-后端pytest)　｜　原第 8 课

两个保存请求都想插入编号 1。A 先插入但没有提交，B 在自己的列表里看不到 1，于是也要插入。只看 SELECT 就决定“肯定能写入”会出错，数据库还要保证主键唯一。若 A 稍后提交，两个 1 就冲突了。

测试用第三条连接观察 PostgreSQL 的等待关系。输入是 A 和 B 的数据库进程编号。成功的证据是数据库明确指出 B 正在等 A，不能只靠程序暂停了一段时间来猜。

**读源码**　[test_pg_commit.py · test_lock_wait_and_timeout](../../../backend/tests/integration/test_pg_commit.py#L119-L132)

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

**两种结局**　B 先成功写了 2。A 及时回滚时，B 随后写入 1 并提交，最后读到 `[0,1,2]`。A 不释放时，B 等待超时得到 `55P03`，测试程序回滚两边，最终只有 `[0]`。[TC-DB-008](../../TEST_PLAN.md#81-后端pytest)测的是这两个分支，测试的超时时长不能直接当作业务请求的配置。

**思考题**　B 在等待前还成功插入了 `2`。如果等待超时，程序回滚 B 的整个事务，`2` 能留下吗？

**参考答案**　不能。两次写入属于同一事务，`2` 还没有提交。回滚后，先前成功的写入也会撤销。

**可选练习**　换成 A 在超时前回滚，B 继续写入并提交，预测最终数据。答案是 `[0, 1, 2]`。原有的 `0` 保留，`1` 和 `2` 都来自 B。

---

## 为什么两个进程都能插入主键 1

**P0.6-06-A · 测试 · 独立 PostgreSQL 实测**　[TC-DB-009](../../TEST_PLAN.md#81-后端pytest)　｜　原第 9 课

两个请求往同一张表插入相同主键时可能要等，为什么两组自动化测试都能写入 1？想象两个 MySQL 实例里都有一张叫 sample 的表，唯一性约束只管各自的表。这里是两个进程各自创建一个独立 PostgreSQL 实例，输入是公共主键 1 和专属标记 11 或 22。

如果两边都只写 1，读错库也可能得到“正确”列表。如果先跑完一边再开另一边，也无法证明同时写入时互不干扰。测试让两边互相发阶段通知，强制写入时间重叠。

**读源码**　[test_pg_parallel.py · _exercise](../../../backend/tests/integration/test_pg_parallel.py#L43-L56)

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

**跟一次并行运行**　A 插入 1、11，B 插入 1、22。A 只见 `[0,1,11]`，B 只见 `[0,1,22]`。若误用同一张表，第二个插入会等待，双方无法正常会合。测试还核对了不同的进程、实例和端口，并交换顺序重跑。代价是独立实例消耗更多资源，不能凭它推断共享业务表没有锁竞争。见 [TC-DB-009](../../TEST_PLAN.md#81-后端pytest)。

**思考题**　如果两边都只查到 `[0, 1]`，单看查询结果能证明它们读的是各自的库吗？

**参考答案**　不能。两边的数据完全相同，读错库也可能得到相同结果。所以 A 额外写入 `11`，B 写入 `22`。提交后 A 必须只看到 `[0, 1, 11]`，B 必须只看到 `[0, 1, 22]`。

**可选练习**　B 先回收，A 再写入 `99`。预测 A 重新连接后能看到什么。答案是 `[0, 1, 11, 99]`。

---

## 删除临时库时断线，怎么判断是否成功

**P0.6-06-A · 测试 · 独立 PostgreSQL 实测**　[TC-DB-010](../../TEST_PLAN.md#81-后端pytest)　｜　原第 10 课

你在 Vue 点击删除，网络突然断开。重发之前需要知道服务器究竟有没有执行。本项目回收一次性测试库时同样会遇到“操作已完成，确认没收到”的情况。直接按名字再删一次，可能碰到刚创建的同名库。

下面只读[故障测试](../../../backend/tests/integration/test_pg_cleanup.py)。输入是本次运行登记的隔离资源 `allocation`，结果要同时满足“确认原目标已不存在”和“删除尝试只有一次”。这个例子不能拿来清理开发库。

**读源码**　[test_pg_cleanup.py · test_disconnect_after_drop_recovers_without_second_drop](../../../backend/tests/integration/test_pg_cleanup.py#L140-L154)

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

**两条断线时间线**　先登记 `pending_review`，再尝试删除。执行后断线，登记仍待核验，确认原实例里目标名和编号均不存在后完成恢复，计数仍为 1。执行前断线也会待核验，但目标可能还在。身份变化、登记被改或仍有连接占用都不能贸然继续。代价是需要保留登记并复核，不能承诺所有中断都会自动清理。只有原管理进程仍在，才能用内存中的创建证据和登记一起判定归属。磁盘文件或名称前缀不能单独授权删除，管理进程整体崩溃与协程取消仍未验证。见 [TC-DB-010 的九个场景](../../TEST_PLAN.md#81-后端pytest)。

**思考题**　重新连接后，发现原来的库名还在，可以直接重试删除吗？

**参考答案**　不能。同名库可能已经换了主人，甚至已经是另一个库。要核对本次创建登记、实例、库名、数据库编号（OID）、所有者和连接占用，再决定是否回收。

**可选练习**　已确认是原实例，原库名和 OID 都查不到了，还要再删一次吗？不用。测试中重新核验后确认已回收，删除只执行了一次。

## 变更记录

- 2026-12-28 · V1.1 · 图解模式 B 的提交可见性。

- 2026-12-27 · V1.0 · 从原学习目录按模块整理，沿用原课的源码和验证记录。
