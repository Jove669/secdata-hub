# P1 认证、租户与权限 / 用户与租户建表

> 文档版本：V1.4
> 文档状态：部分实现
> 最后更新：2026-12-28
> 上级索引：[学习地图](../README.md)　｜　[开发计划 · P1-01](../../DEVELOPMENT_PLAN.md#p1-认证租户与权限)

假设小林可以切换到甲、乙两家公司。`users` 记录小林这个账号，`tenants` 记录两家公司。小林能进入哪家公司由后续的 `tenant_members` 关联。当前先看怎样把前两张表加进已有数据库。

**本模块重点**　[为什么锁定用户要同时改三个字段](#为什么锁定用户要同时改三个字段)。上次的预习保留在前面，教学代号 B 现在对应 [0002](../../../backend/migrations/versions/0002_users_tenants.py)。

## 小林和两家公司怎么连起来

```mermaid
flowchart TD
    user["users · 账号小林<br/>已建表，锁定约束在这里"] --> ma["成员记录 · 小林在甲公司"]
    user --> mb["成员记录 · 小林在乙公司"]
    ta["tenants · 甲公司<br/>已建表"] --> ma
    tb["tenants · 乙公司<br/>同一张表的另一行"] --> mb
    ma --> ra["甲 · 运维工程师<br/>可以查看事件"]
    mb --> rb["乙 · 客户查看者<br/>能看报表，不能查事件"]
    classDef future stroke-dasharray:5 4
    class ma,mb,ra,rb future
```

虚线框是[后续设计](../../adr/ADR-003-tenant-authorization-context.md)。这里假设小林在两家公司都是成员，`tenant_members` 用两行分别记录。按[角色权限表](../../DATA_MODEL.md)的设计，他在甲有 `event:read`，在乙没有。切换到乙就不能查事件。两行指向同一账号，所以锁定的是小林这个人，不能靠切换公司避开锁定。

## 第一张业务表为什么接在 0001 后面

**P1-01 · 数据库 · 迁移预习，0001 历史基线**　[分版本验证](../../TEST_PLAN.md#分版本验证)　｜　原第 28 课

**场景**　现在要把账号和公司存进 PostgreSQL。你熟悉 MySQL 的 `CREATE TABLE`，现在想象两台机器。一台刚装好，另一台上周已运行过项目的第一份数据库变更脚本。怎样让两台机器最后拥有相同的表？

**一个会失败的办法**　直接打开旧脚本 `0001` 补上建表语句。新机器第一次执行能建表，旧机器却可能仍是空的。原因是 Alembic 这个数据库迁移工具按修订号判断还要执行什么。旧机器的版本表已经记着 `0001`，修改文件内容不会自动生成下一次升级。

**读源码**　[0001_baseline.py · 版本声明与 upgrade](../../../backend/migrations/versions/0001_baseline.py#L20-L28)。下面是仓库现有代码。Alembic 读取版本关系，再按数据库当前版本和目标版本选择升级步骤。可以把它类比成前端路由根据当前位置选择下一站。区别是迁移会改变数据库，刷新页面无法重置这些变化。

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

**同一组数据再走一次（设计推演）**　假设后续新增修订 B，声明它的上一版是 `0001`，并在 B 中建立用户表和租户表。B 只是教学代号，预习时还没有创建迁移。新机器依次执行 `0001 → B`，旧机器从 `0001` 执行 B。最后两边都应该有这两张表。验证时还要查真实表结构、唯一约束和非法写入的结果。只看版本号，仍可能漏掉手动改表造成的差异。

**读到这里就够了**　你能指出哪个脚本负责建表、为什么旧机器也会运行它，就可以跟进模型和迁移的实现。想核对字段时再查 [users](../../DATA_MODEL.md#31-users) 和 [tenants](../../DATA_MODEL.md#41-tenants)。

**思考题**　两台机器都显示版本为 `0001`，可以认定它们都有用户表吗？

**参考答案**　不可以。仓库里的 `0001` 从未创建业务表。如果一台机器有用户表，先核对目标数据库、修订链和实际结构，查明差异后再处理。不要直接修改版本记录。

**可选练习**　画出两台机器升级到 B 的路径，标出哪一步真正执行建表。对照 0002 的 `upgrade()` 检查你的判断。

## 为什么锁定用户要同时改三个字段

**P1-01 · 数据库 · 已实现，PostgreSQL 16 实测通过**　[用户模型](../../../backend/app/models/user.py#L11-L23) · [0002 迁移](../../../backend/migrations/versions/0002_users_tenants.py) · [真实写入测试](../../../backend/tests/integration/test_pg_migration.py#L145) · [测试记录](../../TEST_PLAN.md#用户与租户迁移验证)

### 从登录页想一个问题

小林的账号叫 `learner`，已经连续输错 4 次密码。假设下一次仍输错，后端要把账号锁起来。你在 Vue 里可能会先把按钮禁用，再更新错误次数和提示时间。三个赋值都执行完以后，页面才显示最终结果。

现在把这个思路搬到数据库。当前记录是 `active / 4 / NULL`，依次表示账号正常、错了四次、没有锁定时间。`NULL` 是缺值，和空字符串不同。下面是**教学反例**，把一个操作拆成两条 SQL。

```sql
UPDATE users SET failed_login_count = 5 WHERE username = 'learner';
UPDATE users SET status = 'locked', locked_at = now() WHERE username = 'learner';
```

第一条想把记录改成 `active / 5 / NULL`。如果它能单独提交，进程却在第二条前退出，数据库就会记着“错误次数已到上限，账号仍正常”。即使把两条放进同一个事务，本项目的 PostgreSQL 也会在第一条检查新行时就拒绝它。Vue 可以合并渲染，数据库的这条检查不会等到下次更新。

### 从页面到数据库，哪一步已经测过

```mermaid
sequenceDiagram
    participant V as Vue 登录页
    participant F as FastAPI
    participant P as PostgreSQL
    Note over V,P: 登录流程推演，账号已连续输错 4 次
    V->>F: 第五次提交错误密码
    F->>P: 锁住用户行，复核账号状态
    P-->>F: active / 4 / NULL
    Note over F,P: 以下两种更新的约束结果已在独立库验证
    alt 教学反例，只改次数
        F->>P: 写入 active / 5 / NULL
        P-->>F: 拒绝，错误码 23514
    else 一次改齐三列
        F->>P: 写入 locked / 5 / 锁定时间
        P-->>F: 检查通过，尚未提交
        Note over F,P: 后续业务待实现，以下假设全部成功
        F->>P: 同一事务递增认证版本、撤销刷新凭证、写审计
        F->>P: 提交事务
        P-->>F: 提交成功
        F-->>V: 401，本次密码错误
    end
```

**看清两种结果**　`23514` 是测试故意写错数据时数据库给出的错误码。`401` 是[登录接口的设计响应](../../API_SPEC.md#21-认证端点)，表示这次密码错误。锁定成功后再尝试登录才返回 `403`。目前测试直接写数据库，没走页面或登录接口。

### 谁决定这一行能不能写进去

本轮实际调用者是集成测试 `_writes(conn)`。它把 SQL 交给 PostgreSQL，数据库检查**这次更新后的一整行**。合法时，带 `RETURNING` 的更新会把指定列返回给测试。违反检查时，驱动抛出异常。登录接口以后才会调用数据库。

下面摘自 [User 的表定义](../../../backend/app/models/user.py#L13-L23)。SQLAlchemy 是在 Python 中描述表的工具。它把规则写进模型，真正让数据库执行规则的是已经运行过的 0002 建表迁移。

```python
    # 这个特殊属性接收一个元组。括号里每个逗号分开的对象都是表定义的一部分。
    __table_args__ = (
        # CheckConstraint(条件, name=名字) 返回一个约束对象。IN 表示状态只能从三个值中选。
        CheckConstraint("status IN ('active', 'disabled', 'locked')", name="status"),
        # 认证版本只允许正数。这条只看当前值，无法比较上一次版本。
        CheckConstraint("auth_version > 0", name="auth_version"),
        # BETWEEN 包含两个端点，0 和 5 都合法。它单独看不出 5 和 active 是否冲突。
        CheckConstraint("failed_login_count BETWEEN 0 AND 5", name="failed_login_count"),
        # 第五次失败须一次写齐三个字段，避免留下已达上限却仍可用的账户。
        # 这里开始创建跨列约束。接下来两段相邻字符串由 Python 自动拼成一个 SQL 条件。
        CheckConstraint(
            # 第一种合法组合。AND 要求三项同时成立。IS NOT NULL 表示已记录锁定时间。
            "(status = 'locked' AND locked_at IS NOT NULL AND failed_login_count = 5) OR "
            # OR 连接另一种合法组合。<> 在 SQL 里表示不等于。未锁定时不能留有锁定时间。
            "(status <> 'locked' AND locked_at IS NULL AND failed_login_count < 5)",
            # 项目命名规则补上 ck_users_ 前缀，报错时可以直接定位是哪条规则拒绝了更新。
            name="lock_state",
        ),
    )
```

可以先用 JS 的 `&&` 和 `||` 理解两组条件。区别在于 SQL 还有“未知”这个判断结果，`CHECK` 只会拒绝明确为假的条件。所以可空时间要用 `IS NULL` 或 `IS NOT NULL` 判断，写成 `locked_at = NULL` 可能放过错误记录。状态和次数本身还有非空约束。

### 跟着同一个账号跑两次

1. **失败**　测试只把小林的次数从 4 改为 5。第一组条件要求已锁定，第二组要求次数小于 5，两组都不成立。测试收到 PostgreSQL 错误码 `23514` 和约束名 `ck_users_lock_state`。测试用保存点撤销这次失败的尝试，重新查询仍是 `active / 4 / NULL`。保存点可以理解成事务内的一次局部存档。
2. **成功**　仍从这行出发，测试在同一条 `UPDATE` 里写入 `locked`、`5` 和 `2026-12-28 16:00:00+08`。第一组条件成立，`RETURNING` 读回 `locked / 5 / 08:00 UTC`。时间换了表示方式，指向同一时刻。测试结束后回滚合成数据。

**代价和边界**　所有写入者都要一起维护这三列。数据库能拒绝不一致的结果，无法知道小林是不是真的输了五次密码，也不会主动替你数次数、撤销登录凭证或写审计。后端还要实现这些操作。

**思考题**　小林现在是 `locked / 5 / 有时间`。管理员解锁时只把状态改成 `active`，会成功吗？

**参考答案**　会被同一条约束拒绝。改成 `active` 后，时间必须为空、次数必须小于 5。项目的解锁业务还要求把次数清零，所以应一起写入 `active / 0 / NULL`。数据库会放行 `active / 4 / NULL`，但后端不能把它当成正确的解锁结果。

**可选练习**　把这两个组合代入上面的两段 SQL，指出哪条规则来自数据库，哪条需要后端单独保证。

## 变更记录

- 2026-12-28 · V1.4 · 同步迁移测试 `_writes` 的源码位置。

- 2026-12-28 · V1.3 · 跟随 0003 的测试文件调整，更新 0002 写入证据的起始行。

- 2026-12-28 · V1.2 · 补账号与成员关系图、第五次密码错误时序图，区分已测约束和待实现的登录流程。

- 2026-12-28 · V1.1 · P1-01 用小林的第五次密码错误解释表级检查与真实写入结果。

- 2026-12-27 · V1.0 · 从原学习目录按模块整理，沿用原课的源码和验证记录。
