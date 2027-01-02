# P1 认证、租户与权限 / 用户与租户

> 文档版本：V1.12
> 文档状态：部分实现
> 最后更新：2027-01-02
> 上级索引：[学习地图](../README.md)　｜　[开发计划 · P1-01、02、09](../../DEVELOPMENT_PLAN.md#p1-认证租户与权限)

假设小林可以切换到甲、乙两家公司。`users` 记录小林这个账号，`tenants` 记录两家公司。小林能进入哪家公司由 `tenant_members` 记录，实际访问还须后端判权。

**本轮只读**　[为什么相同的密码存进去却不一样](#为什么相同的密码存进去却不一样)。初始口令经受保护的管道交给后端，数据库保存验证用的哈希，后续登录再核验。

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
    class ra,rb future
```

成员表已在 0005 验证。虚线框表示角色对应的[授权设计](../../adr/ADR-003-tenant-authorization-context.md)。这里假设小林在两家公司都是成员，`tenant_members` 用两行分别记录。按[角色权限表](../../DATA_MODEL.md)的设计，他在甲有 `event:read`，在乙没有。切换到乙就不能查事件。两行指向同一账号，所以锁定的是小林这个人，不能靠切换公司避开锁定。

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

**P1-01 · 数据库 · 已实现，PostgreSQL 16 实测通过**　[用户模型](../../../backend/app/models/user.py#L11-L23) · [0002 迁移](../../../backend/migrations/versions/0002_users_tenants.py) · [真实写入测试](../../../backend/tests/integration/test_pg_migration.py#L155) · [测试记录](../../TEST_PLAN.md#用户与租户迁移验证)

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

**看清两种结果**　`23514` 是测试故意写错数据时数据库给出的错误码。`401` 是[登录接口的设计响应](../../API_SPEC.md#21-认证端点)，表示这次密码错误。锁定成功后再尝试登录才返回 `403`。本节的约束测试直接写数据库。第 61 轮已实测服务层的[拒绝与提交](003-refresh-tokens.md#为什么第五次输错密码还要提交)，没走页面或登录接口。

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

## 小林离开甲公司后为什么还能重新加入

**P1-01 · 数据库 · PostgreSQL 16 已实测，成员管理接口待实现**　[0005 迁移](../../../backend/migrations/versions/0005_tenant_members.py#L42-L49) · [成员模型](../../../backend/app/models/tenant_member.py) · [真实写入测试](../../../backend/tests/integration/test_pg_migration.py#L315-L386) · [测试结果](../../TEST_PLAN.md#租户成员迁移验证)

### 一个人可以在两家公司做不同的事

小林为两家公司维护安全设备。甲公司让他当运维工程师，乙公司只允许他查看报表。平台里每家公司叫一个租户，`users` 表记录账号，`tenant_members` 的一行记录一个账号在一家公司的一次任职。

现在小林离开甲公司，几个月后又回来，这次只能当客户查看者。管理员希望看到两段任职历史，同时不影响他在乙公司的工作。问题来了，怎样既不让管理员重复添加小林，又允许他回来？

### 先试试你在 MySQL 里可能会写的规则

假设你熟悉 Vue 的成员列表。点“移除”后，列表里少了一行。为了日后查清谁在什么时候移除了小林，数据库保留原行，填写 `removed_at`（移除时间）和 `removed_by`（操作人编号）。`removed_at IS NULL` 表示还没有移除时间，属于当前有效关系。

如果像下面这样要求公司和用户的组合在**整张表**里唯一，就会遇到麻烦。这是教学反例。

```sql
UNIQUE (tenant_id, user_id)
```

小林第一次进入甲公司时，表里有了“甲＋小林”。移除之后，这一对编号仍在旧行里。重新加入时，哪怕换了角色、生成了新记录编号，整张表的唯一约束仍会拒绝他。直接改回旧行又会丢掉第一次离开的信息。

### 只比较仍在任的记录

PostgreSQL 的**部分唯一索引**可以指定哪些行参与判重。先把它想成 Vue 里的 `members.filter(m => m.removedAt === null)`。数据库的区别是它还会检查写入，哪怕有人绕开页面直接提交 SQL，重复的有效关系照样会被拒绝。

```mermaid
flowchart TD
    add["给甲公司添加小林"] --> check{"是否已有甲＋小林的有效行？"}
    check -->|"有，哪怕换角色"| stop["拒绝重复写入 · 23505"]
    check -->|"没有"| create["写一条新成员记录，生成新 ID"]
    create --> remove["移除时填上时间和操作人"]
    remove --> history["旧行留在表里，退出判重范围"]
    history -->|"再次申请加入"| check
```

下面摘自 [0005 的 upgrade()](../../../backend/migrations/versions/0005_tenant_members.py#L12-L49)。Alembic 在升级数据库时调用它一次。索引建好后，日常插入由 PostgreSQL 检查，前端不需要再调用这个函数。

```python
# 无需传参，-> None 表示函数不返回业务数据。省略前面的建表代码，只读建索引这一步。
def upgrade() -> None:
    # op 是 Alembic 的迁移操作模块。create_index 让数据库建立索引，调用方无需接收返回值。
    op.create_index(
        # 索引名称。遇到重复记录时，驱动会把这个名字带回给测试。
        "uq_tenant_members_active",
        # 指定在哪张表上检查，用户账号表不受这条索引影响。
        "tenant_members",
        # 以公司和用户组成一对。角色不参与比较，否则换角色就能重复加入。
        ["tenant_id", "user_id"],
        # 这个关键字参数开启唯一性检查。普通索引本身不会阻止重复。
        unique=True,
        # sa.text 将固定的 SQL 条件交给 SQLAlchemy。只有还未移除的行进入这个索引。
        postgresql_where=sa.text("removed_at IS NULL"),
    )
```

### 沿着测试走一遍

[测试函数 _membership_writes](../../../backend/tests/integration/test_pg_migration.py#L315)用合成数据直接写数据库。插入时传入公司、用户和角色的编号，用 `RETURNING` 取回新编号和时间。下表用甲、乙和小林代替 UUID。

| 操作 | 结果 | 依据 |
|---|---|---|
| 小林以运维工程师身份加入甲 | 成功 | 甲还没有小林的有效行 |
| 小林以客户查看者身份加入乙 | 成功 | 乙＋小林与甲＋小林不同 |
| 另一个用户加入甲 | 成功 | 公司相同，用户不同 |
| 小林换成客户查看者，再次加入甲 | 拒绝 | 命中 `uq_tenant_members_active`，错误码 `23505` 表示唯一性冲突 |
| 记录小林从甲移除的时间和操作人 | 成功 | 旧行仍在，已不参与判重 |
| 小林以客户查看者身份重新加入甲 | 成功 | 新 ID 与旧 ID 不同，乙的记录保持原样 |

测试最后查回小林的三条记录，甲的旧行仍是运维工程师，甲的新行和乙的原行都是客户查看者。测试还验证了只填一个移除字段、时间早一微秒都会失败，恰好等于加入时间可以通过。测试结束后回滚合成数据。

**代价和边界**　历史行会一直占用存储。业务查当前成员时必须按目标租户筛选，并写明 `removed_at IS NULL`。索引不会自动隐藏旧行，也不能替后端检查角色资格、保护历史免遭改写或记录审计。这些接口行为和并发撤权还待验证。

**思考题**　如果把 `role_id` 也放进唯一索引的列清单，前面哪一步会出现意外？

**参考答案**　第四步。已有“甲＋小林＋运维工程师”，这次写“甲＋小林＋客户查看者”，两组三列值不同，数据库会放行。小林就同时有了两条有效成员记录。因此索引只比较公司和用户。

**可选练习**　给最后三条记录分别标上“历史”或“有效”，再试着写一条只查小林在甲公司当前角色的 SQL。

## 为什么相同的密码存进去却不一样

**P1-02 · 后端服务与数据库 · 已在 PostgreSQL 16 实测，登录接口待实现**　[入口](../../../scripts/seed.py) · [服务](../../../backend/app/services/bootstrap.py#L82-L96) · [密码测试](../../../backend/tests/unit/test_bootstrap.py) · [真实库验证](../../TEST_PLAN.md#首个平台管理员验证)

### 小林的密码去哪了

安全设备把日志发给平台，平台要接收、解析，再按规则转发。谁有权管理这些客户和设备？系统刚装好，一个用户都没有，没法让已有管理员登录来创建第一人。于是部署人员在独占的初始化时段，用[离线命令](../../../scripts/README.md#首个平台管理员)建立第一个平台管理员小林。Vue 页面没有这个入口。

我们把用户名记为 `lin`，用 **P** 代指测试时随机生成的一条合格密码。P 只是符号，别把真实密码填到笔记里。脚本收到两行输入，成功后告诉你“已创建”。用户表有一列叫 `password_hash`。现在只学它为什么存一段验证信息，以及登录时怎么用。

### 从前端最容易想到的做法开始

如果为了登录方便，把 P 原样存入数据库，下次直接比较，两边相等就放行。这样一份数据库备份泄露，别人就能直接读到 P。把 P 转为 Base64 也一样，解码就能还原。

另一个看似合理的写法是先算一次固定摘要，以后对新输入做完全一样的计算再比较。但两个账号恰好使用同一个 P 时，两段摘要也相同。拿到表的人能一眼发现哪些人用着一样的密码。通用摘要计算很快，也方便批量尝试猜测。

**盐**是一份每次保存密码时重新随机生成的数据。它可以和结果放在一起，无须保密。Argon2id 是专门用于密码的哈希算法，计算时还要求投入一定的时间和内存。库返回的编码字符串自带算法、参数、盐和计算结果，不含可直接解码还原的 P。即便使用了盐，弱密码仍可能被猜中。

```mermaid
flowchart TD
    P["同一份合格密码 P"] --> a["第一次 hash · 随机盐 A"]
    P --> b["第二次 hash · 随机盐 B"]
    a --> one["编码结果 H1"]
    b --> two["编码结果 H2，与 H1 不同"]
    one --> verify["verify 读取 H1 中的盐和参数"]
    verify --> ok["输入 P · 匹配"]
    verify --> no["输入另一个值 · 不匹配"]
```

### 看代码怎样分开计算和写库

下面摘自 [bootstrap_admin](../../../backend/app/services/bootstrap.py#L82-L96)。`factory` 是创建数据库会话的工具，`SecretStr` 只帮助避免打印时意外泄露，内存里仍有原值。教学注释贴在原语句上方。

```python
# async def 声明异步函数。调用方要等待本次操作真正结束才能报告成功。
async def bootstrap_admin(
    # 冒号后是类型提示。数据库会话由 factory 按需创建，用户名与密码分开传入。
    factory: async_sessionmaker[AsyncSession], username: str, password: SecretStr
# 返回的是创建、未变或拒绝三种状态之一，不把口令和哈希带回去。
) -> BootstrapResult:
    # 先检查首建输入。比如只给一个字母会在这里停止，数据库还没打开。
    validate_credentials(username, password)
    # get_secret_value 取出 P。把 hash 函数本身和 P 交给工作线程，等待编码结果 H1。
    # 这里不能先写 hash(P) 再传给 to_thread，否则昂贵的计算已经在主线程做完。
    digest = await asyncio.to_thread(_HASHER.hash, password.get_secret_value())
    # 哈希完成后才开始接触数据库，避免在计算期间占住数据库锁。
    try:
        # 外层会话负责还连接，内层事务负责提交或回滚。提交报错也会退出外层。
        async with factory() as session, session.begin():
            # 这里单独处理数据库操作失败，和提交结果未知分开。
            try:
                # _attempt 核对预置权限与已有账号，满足首建条件才把 H1 写入用户表。
                result = await _attempt(session, username, digest)
            # 数据库操作出错时，先等待回滚完成。下面的标记异常供外层记录失败。
            except SQLAlchemyError:
                await session.rollback()
                raise _RolledBack from None
        # 事务退出没有抛异常，才把业务结果交给脚本。后续异常分支见原文件。
        return result
```

如果你熟悉 JS，`await` 像在 Vue 里等一个 Promise。关键区别在于，单写 await 不会把耗时计算搬到另一条线程。这里实际安排线程工作的是 `asyncio.to_thread`。本次采用的参数让一次哈希按 64 MiB 内存成本、3 轮和并行度 4 计算。这是参数，不是实测的进程内存峰值或并发能力。

### 用同一组输入判断成功和失败

1. **已实测**　同一个 P 连续算两次，得到不同的 H1、H2。调用库的 `verify(H1, P)` 和 `verify(H2, P)` 都通过，因为它知道该读哪份盐。真实库测试还从新连接读回哈希，确认用原密码能验证通过。
2. **容易写错的判断**　如果重新调用 `hash(P)` 得到 H2，再问 H2 是否等于 H1，明明输入正确也会误判。这是根据上述实测推演的登录错误。[第 61 轮登录服务](003-refresh-tokens.md#为什么第五次输错密码还要提交)已使用库的 verify，将密码不匹配异常转换为内部结果。接口还需统一处理，不能直接把异常发给页面。
3. **重跑也不能改密**　同名、原始状态、唯一平台绑定和成功记录都正确时，换另一条合格密码重跑，结果是“未更改”。真实测试查回原哈希后仍能用 P 验证。这个入口不能拿来找回密码。
4. **验证边界**　首建测试只核实首次改密标记。第 66 轮[本人改密](../../TEST_PLAN.md#本人改密验证)复用[密码规则](../../../backend/app/services/password_policy.py)，已有用户无需重新通过首建用户名校验。Vue 与登录接口仍待联验。

**思考题**　小林输入了正确的 P，后端新算出的字符串和表中的 H1 不同。现在能断定他输错了吗？

**参考答案**　不能。新一次 hash 又生成了随机盐。应该把存下来的整段 H1 和本次输入交给 verify，让库用原来的盐和参数核对。验证成功后还要检查账号状态及改密要求，才能判断允许哪些操作。

**可选练习**　只读[独立盐测试](../../../backend/tests/unit/test_bootstrap.py)，找出哪两条断言能同时证明“结果不同”和“原密码都能通过验证”。

## 为什么用户列表的总数也要检查权限

**P1-09 · 用户与租户 · FastAPI、SQLAlchemy 和 PostgreSQL · 已在进程内挂载路由并验证真实库，默认应用和页面待接入**　[请求入口](../../../backend/app/api/v1/users.py) · [服务](../../../backend/app/services/users.py) · [真实库测试](../../../backend/tests/integration/test_pg_authorization.py#L886) · [验证边界](../../TEST_PLAN.md#用户列表验证)

### 页面只显示两个人，分页器却说有六个人

小林是甲公司的管理员，查看用户列表时，Vue 表格需要两份信息。data 是当前页的行，page.total 是总共能看到多少人。假设每页显示两人，试着预测页数。

[测试数据](../../../backend/tests/integration/test_pg_authorization.py)里有 6 个未软删除的账户，其中甲公司有 lin、other、admin。lin 和 other 同时属于乙。另有一条已软删除的用户记录仍关联甲，不能出现在任何一份名册。other 虽然被禁用，仍是甲的成员。能不能登录和是否还在名册里，是两个问题。

下面是容易写错的 **JS 教学示例**。all 代表平台的 6 人，假设已按编号排好序。

```js
const visible = all.filter(user => user.inCompanyA)
const data = visible.slice(0, 2)
const total = all.length
```

第一页确实只显示 lin、other，但分页器显示 6 人、3 页。小林由此知道平台还有 3 个甲以外的账户。仅凭这个数字无法确定它们都属于乙。即使把 total 改为 data.length，得到的 2 也只是本页人数，第二页的 admin 就被漏掉了。应当取 visible.length。这个类比只解释顺序，真实系统不能把其他公司的数据发到浏览器再过滤。

### 后端怎样让两个数字来自同一批人

[路由](../../../backend/app/api/v1/users.py)固定使用 Operation.USERS。权限依赖核实小林在甲同时有 user:read 和 member:read。[仓储的 tenant_users](../../../backend/app/repositories/users.py#L12)用 EXISTS 检查此人是否仍有甲的有效成员关系，再排除软删除账户。传给 _page 的 visible 是这条查询的描述，此时尚未把所有用户加载到 Python。

下面是 [repositories/users.py 的 _page](../../../backend/app/repositories/users.py#L38-L52) 中的实际语句，保留原缩进并加上教学注释。先用第 1 页走一遍，size 为 2，offset 为 0。

```python
    # cte 给这次查询中的可见范围取名，后面两处都引用它，不会创建永久表。
    scoped = visible.cte("visible_users")
    # 对三名可见用户做 COUNT(*)。label 命名结果列，subquery 让它能被外层查询引用。
    totals = select(func.count().label("total")).select_from(scoped).subquery()
    # 从同一个范围取一页。括号让调用可以分行书写。
    page = (
        select(scoped)
        # .c 访问列。用户编号唯一，避免同名的人在排序时互换位置。
        .order_by(scoped.c.id)
        # 第 1 页跳过 0 行。bindparam 绑定参数，BigInteger 可容纳大页码产生的偏移。
        .offset(bindparam("row_offset", offset, type_=BigInteger))
        # 最多取两行，再把这一页作为子查询。
        .limit(size)
        .subquery()
    )
    # 左侧的总数只有一行。ON true 让它配上每个用户，右侧空时仍保留总数。
    statement = (
        select(totals.c.total, page).select_from(totals.outerjoin(page, true())).order_by(page.c.id)
    )
    # 到这里才真正执行一条 SQL，等待数据库结果。all 只取这条语句返回的行。
    rows = (await session.execute(statement)).all()
    # 取第一行的总数。列表推导式跳过空页占位行，避免返回一个编号为空的假用户。
    return rows[0].total, [row for row in rows if row.id is not None]
```

为什么把两部分放进一条 SQL？如果先数出 3 人，另一位管理员随后移除了 admin，再单独查第 2 页，就可能得到总数 3、第二页却空的结果。单条查询让这次计数和本页基于同一份数据库快照。精确统计仍有成本，而且翻到下一页是新请求，成员关系可能已经变化。

| 只改变 page | 跳过几行 | 返回的用户名 | total | totalPages |
|---|---:|---|---:|---:|
| 1 | 0 | lin、other | 3 | 2 |
| 2 | 2 | admin | 3 | 2 |
| 3 | 4 | 空数组 | 3 | 2 |

[分页测试](../../../backend/tests/integration/test_pg_authorization.py#L886)逐页核对了上表。第 3 页在数据库里还有一行 total=3、用户编号为空的结果。最后一行 Python 代码把它转成总数 3 和空数组。作为对照，[平台管理员查询没有成员的丙](../../../backend/tests/integration/test_pg_authorization.py#L918)，数据同样为空，但 total 和 totalPages 都为 0。

**思考题**　只把 other 从甲移除，保留他在乙的身份。小林再次请求甲的第 2 页，每页 2 人。data、total 和 totalPages 分别是什么？重新加入甲后呢？

**参考答案**　移除后甲只剩 lin、admin。第 2 页为空，total 为 2，totalPages 为 1。重加后第 2 页恢复 admin，总数 3、共 2 页。旧成员关系仍有 removed_at，新关系才有效。[移除与重加测试](../../../backend/tests/integration/test_pg_authorization.py#L952)直接核对了两家公司的名册和甲的总数。这里的第 2 页结果由实测成员和排序规则推导。

## 变更记录

- 2027-01-02 · V1.12 · 用甲公司名册、空页和重加讲解同范围计数。

- 2027-01-01 · V1.11 · 更新首建代码定位，区分共享密码规则和入口校验。

- 2026-12-31 · V1.10 · 从约束和首建链接至登录服务实测。

- 2026-12-30 · V1.9 · 第 60 轮，从首个管理员理解独立盐与密码验证。

- 2026-12-30 · V1.8 · 迁移调用入口供模式 B 和 C 共用，更新原测试位置。

- 2026-12-29 · V1.7 · 同步 0007 引入后的真实写入测试位置。

- 2026-12-29 · V1.6 · 跟随 0006 更新真实写入测试位置。

- 2026-12-29 · V1.5 · 第 55 轮补充租户成员表与部分唯一索引的真实写入验证。

- 2026-12-28 · V1.4 · 同步迁移测试 `_writes` 的源码位置。

- 2026-12-28 · V1.3 · 跟随 0003 的测试文件调整，更新 0002 写入证据的起始行。

- 2026-12-28 · V1.2 · 补账号与成员关系图、第五次密码错误时序图，区分已测约束和待实现的登录流程。

- 2026-12-28 · V1.1 · P1-01 用小林的第五次密码错误解释表级检查与真实写入结果。

- 2026-12-27 · V1.0 · 从原学习目录按模块整理，沿用原课的源码和验证记录。
