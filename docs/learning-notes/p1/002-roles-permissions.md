# P1 认证、租户与权限 / 角色与权限

> 文档版本：V1.9
> 文档状态：部分实现
> 最后更新：2027-01-02
> 上级索引：[学习地图](../README.md)　｜　[开发计划 · P1-01、02、11、12](../../DEVELOPMENT_PLAN.md#p1-认证租户与权限)

```mermaid
flowchart LR
    cli["初始化脚本"] --> svc["seed_roles 核对整套清单"]
    svc --> repo["仓储读写 PostgreSQL"]
    repo --> tables["角色、权限、角色权限关系"]
    tables -.-> check["请求时重查目标公司的当前成员及角色"]
```

## 为什么权限码唯一还不够

**P1-01 · 数据库 · 已在 PostgreSQL 16 实测**　[权限模型](../../../backend/app/models/permission.py#L9-L17) · [0003 迁移](../../../backend/migrations/versions/0003_roles_permissions.py) · [真实写入](../../../backend/tests/integration/test_pg_migration.py#L213-L261) · [结果和边界](../../TEST_PLAN.md#角色与权限迁移验证)

### 小林能看哪家公司的日志

安全团队同时服务甲、乙两家公司，每家公司在平台里叫一个租户。按项目设计，平台先接收防火墙日志，再把各设备不同的字段整理成统一的事件，最后转发给对应公司的分析系统。小林也能通过 Vue 管理台查事件。要防止甲公司的人员看到乙公司的记录，后端得知道小林在目标公司负责什么、具体能做哪些操作。

**角色**表示一组职责，例如运维工程师。**权限**表示允许做的一件事，例如查看事件。程序用一段稳定的字符串标识这件事，叫权限码，例如 `event:read`。角色表、权限表就像两张字典，先把可用的名称和含义登记清楚。

```mermaid
flowchart TD
    ui["Vue 选择甲公司，打开事件列表"] --> api["FastAPI 核对小林在甲的身份和权限"]
    api --> member["tenant_members 成员关系 · 已建表"]
    member --> role["roles 角色 · 已建表"]
    role --> link["role_permissions 角色权限关系 · 已建表"]
    link --> perm["permissions 权限 · 已建表"]
    perm --> decision["后端核对完整权限码和访问范围 · 首批服务已验"]
```

上图只画单租户查询的设计。单做迁移，两张字典表仍是空的。如何填入权限见[本轮初始化](#为什么重跑初始化不能自动补回权限)。下面直接测试权限表，输入是几行合成记录，输出是新记录的 UUID 或数据库拒绝的原因。UUID 可以理解为数据库生成的一串唯一编号。

### 先让只检查名字的办法出一次错

想象你在 Vue 写一份菜单配置，用 JS 的 `Map` 保存权限。键是权限码，值是“资源和动作”。资源表示操作的对象，动作表示具体做什么。

```js
// 教学反例。两个键不同，Map 会留下两项。
const menu = new Map()
menu.set('event:read', { resource: 'event', action: 'read' })
menu.set('event:view', { resource: 'event', action: 'read' })
```

现在“查看事件”有两个名字。假设配置给小林分配了第二个名字，后端却只检查第一个名字，即使页面文字相同，检查也会失败。`event:view` 是故意编造的反例，不属于项目权限清单。只让权限码唯一，数据库也会接受这两个名字。

### 一条记录要过两道检查

下面是 [Permission 类](../../../backend/app/models/permission.py#L9-L17)的真实定义，保留源码语句，补上教学注释。SQLAlchemy 用 Python 描述表结构。Alembic 执行 0003 脚本后，PostgreSQL 才会对写入执行相应检查。

```python
# class 声明一个类。继承的第一个类提供 UUID 主键，Base 让 SQLAlchemy 识别这张表。
class Permission(UUIDPrimaryKeyMixin, Base):
    # Python 类名用单数，实际 SQL 操作的表名是 permissions。
    __tablename__ = "permissions"
    # 同一资源可有多个动作，但换一个权限码也不能重复登记同一组合。
    # 传入两个列名，得到一条组合唯一约束。外层括号里的尾逗号让它成为只有一项的元组。
    __table_args__ = (UniqueConstraint("resource", "action"),)

    # Mapped[str] 表示它映射成非空字符串列。mapped_column 返回列定义，unique=True 单独限制编码。
    code: Mapped[str] = mapped_column(String(64), unique=True)
    # resource 最多 32 个字符。event 可以出现多次，因为事件能有不同操作。
    resource: Mapped[str] = mapped_column(String(32))
    # action 也能重复。查看事件与查看设备都可以用 read。
    action: Mapped[str] = mapped_column(String(32))
    # str | None 表示可缺省，数据库允许 NULL。描述只为人阅读，不参与上面的两道检查。
    description: Mapped[str | None] = mapped_column(String(128))
```

如果熟悉 MySQL，可以把两道检查写成 `UNIQUE(code)` 和 `UNIQUE(resource, action)`。第二条把两列合在一起看。误写成两列各加一个 `unique=True`，会让所有资源里只有一条记录能叫 `read`。

### 跟着测试写五次

[测试函数 _dictionary_writes](../../../backend/tests/integration/test_pg_migration.py#L213)先写入前三行，再尝试两次错误输入。每个反例失败后都回到尝试前的状态，所以能接着测下一行。

| 权限码 | 资源 | 动作 | PostgreSQL 实测 |
|---|---|---|---|
| `event:read` | event | read | 成功，第一条记录 |
| `event:read:all` | event | read_all | 成功，同一资源的另一种动作 |
| `device:read` | device | read | 成功，另一种资源也能查看 |
| `event:read` | device | write | 拒绝，编码已被第一行占用 |
| `event:view` | event | read | 拒绝，组合已被第一行占用 |

后两次都返回错误码 `23505`，表示唯一性冲突。调试时要看约束名。第四行命中 `uq_permissions_code`，第五行命中 `uq_permissions_resource_action`。最后只有三条，测试结束后全部回滚。

**边界**　两道检查能防重复，无法判断一个新名字是否准确描述了一个新动作。两条唯一约束也各需要一个索引，写入时都要维护。预置数据还须按[权限矩阵](../../DATA_MODEL.md#36-v1-预置角色与权限矩阵dec-008dec-009dec-014)核对。跨公司查事件需同时满足平台作用域、普通查看权和额外的跨租户查看权。不能靠字符串前缀推断权限。本次只实测了表约束。

**思考题**　假设表里仍有前三行。现在提交 `report:read / report / read`，动作 `read` 已出现过两次。数据库会拒绝吗？

**参考答案**　按本轮规则会通过。权限码 `report:read` 没出现过，组合 `(report, read)` 也是新的。单独重复一个动作不冲突。这个判断是教学推演，测试没有插入这一行。

**可选练习**　把最后一行反例中的权限码也改成 `event:read`，想想为什么这时难以单独证明组合唯一约束生效。

## 为什么两个编号合起来才是一条授权记录

**P1-01 · 数据库 · PostgreSQL 16 已实测表约束，接口判权待实现**　[0004 建表](../../../backend/migrations/versions/0004_role_associations.py#L22-L33) · [合成数据测试](../../../backend/tests/integration/test_pg_migration.py#L263-L312) · [测试记录](../../TEST_PLAN.md#角色关联迁移验证)

### 从一个 Vue 多选框想起

安全团队要查看多家公司的设备和日志。假设做一个 Vue 页面，能勾选某个角色可以做的操作。平台管理员可以查看设备和事件，客户查看者只能在这两项里查看设备。这个页面用来帮助理解，V1 的授权关系由初始化脚本写入，没有编辑权限的页面。

角色和权限都已有各自的编号。为了读起来方便，用 A 代表平台管理员，B 代表客户查看者，D 代表查看设备，E 代表查看事件。测试用的是真实 UUID，字母只是简写。

```mermaid
flowchart LR
    a["A 平台管理员"] --> ad["A + D"]
    a --> ae["A + E"]
    b["B 客户查看者"] --> bd["B + D"]
    ad --> d["D 查看设备"]
    bd --> d
    ae --> e["E 查看事件"]
```

中间每个框就是 `role_permissions` 的一行。一个角色可以连到多项权限，一项权限也能连到多个角色，这种关系叫**多对多**。

如果只把角色编号当作主键，写入 `(A, D)` 后，再写 `(A, E)` 就会因为 A 重复而失败。如果只把权限编号当作主键，`(B, D)` 又会因为 D 已出现而失败。你在 Vue 里用一个数组表示多个勾选，数据库里把每个勾选拆成单独一行，**整对编号才是这一行的身份**。

### 数据库怎么记住这条规则

下面是 [0004 的 upgrade()](../../../backend/migrations/versions/0004_role_associations.py#L22-L33) 中的第二次建表。Alembic 是执行数据库版本变更的工具。它在升级时调用这段代码，把表结构交给 PostgreSQL。这里的 `op` 提供迁移操作，`sa` 是 SQLAlchemy 的简写。

```python
# Alembic 升级时调用此函数，省略前面创建 user_roles 的语句。
def upgrade() -> None:
    # create_table 接收表名、列和约束，执行建表并返回表对象。这里不需要使用返回值。
    op.create_table(
        # 第一项是表名，每一行表示一项角色与权限的对应关系。
        "role_permissions",
        # 第一列放已有角色的 UUID。nullable=False 要求填写，数据库不会另造一个角色编号。
        sa.Column("role_id", sa.UUID(), nullable=False),
        # 第二列放已有权限的 UUID。缺少任何一边就无法表达一次关联。
        sa.Column("permission_id", sa.UUID(), nullable=False),
        # 联合主键由两列共同组成。op.f 标记已经按项目规则命好的名称，便于定位报错。
        sa.PrimaryKeyConstraint("role_id", "permission_id", name=op.f("pk_role_permissions")),
        # 外键检查引用的记录是否存在。第一组列表放本表列名，第二组放被引用的表和列。
        sa.ForeignKeyConstraint(
            ["role_id"], ["roles.id"], name=op.f("fk_role_permissions_role_id")
        ),
        # 另一条外键独立检查权限编号。即使组合没重复，也不能指向不存在的权限。
        sa.ForeignKeyConstraint(
            ["permission_id"], ["permissions.id"], name=op.f("fk_role_permissions_permission_id")
        ),
    )
```

如果用 MySQL 的写法记忆，核心就是 `PRIMARY KEY (role_id, permission_id)`。数据库还要维护主键索引，查出权限名称时需要连接权限表。好处是同一项权限只需维护一份名称和定义。

### 跟着真实测试判断一次

[测试函数 _association_writes](../../../backend/tests/integration/test_pg_migration.py#L263) 拿到数据库连接，取出上述四个编号，用 `executemany` 对每对参数执行一次插入。下表把成功的三行和两个反例放在一起。

| 新写入的组合 | 数据库怎么判断 | 结果 |
|---|---|---|
| A + E | 两边都存在，组合首次出现 | 成功 |
| A + D | A 相同，权限不同 | 成功 |
| B + D | D 相同，角色不同 | 成功 |
| 再写 B + D | 整对编号都重复 | 主键冲突，错误码 `23505` |
| B + 不存在的权限编号 | 组合没重复，但权限字典查不到这个编号 | 外键冲突，错误码 `23503` |

测试用保存点逐次撤销失败的尝试，接着检查删除被引用的 D 也会被拒绝。最后把角色表、关联表和权限表连接起来，查回的正好是前三对。测试结束会撤销这些合成记录。

**还差哪一步**　另一张新表 `user_roles` 记录哪个用户拥有平台角色。外键能确认 B 是个真实角色，却无法判断 B 能否作为平台角色授予。按本项目设计，B 属于租户，应该通过 [0005 租户成员表](001-users-tenants.md#小林离开甲公司后为什么还能重新加入)关联具体公司。后端写入之前还要核对角色范围、操作者权限等条件。表约束通过不能证明用户已经有权查看某家公司的事件。

**思考题**　前三行已经存在，假如有人尝试写入 `(B, E)`，只看这张表的主键和外键，会被拒绝吗？项目允许给客户查看者这项权限吗？

**参考答案**　仅按这三条约束判断，B 和 E 都存在，组合又是新的，所以会通过。但按项目的[权限矩阵](../../DATA_MODEL.md#36-v1-预置角色与权限矩阵dec-008dec-009dec-014)，客户查看者无权查看事件。后续初始化和授权测试必须检查具体组合。这一问是设计推演，真实测试没有给 B 写入 E。

**可选练习**　只看错误码 `23503` 能知道缺的是角色还是权限吗？回到建表代码，找出两条外键各自的名字。

## 为什么重跑初始化不能自动补回权限

**P1-02 · 后端服务与 PostgreSQL · 独立库已实测，接口判权待实现**　[入口](../../../scripts/seed.py) · [服务](../../../backend/app/services/role_seed.py#L70-L85) · [真实测试](../../../backend/tests/integration/test_pg_role_seed.py) · [TC-AUTH-033](../../TEST_PLAN.md#预置权限验证)

### 先看小林能看到什么

甲公司的防火墙发来一条日志，平台计划把它接收、解析成事件，再转发到指定系统。小林是运维工程师，在 Vue 管理台选中甲公司查事件。按设计，他可以有普通查看权 `event:read`，但不能因此查看全部公司的事件。这里是业务推演，登录、逐请求判权和日志链路还没跑通。

今天做的是页面打开之前的一步。新库建好后，[初始化脚本](../../../scripts/README.md#预置权限初始化)要写入一份固定的起始数据，常叫“种子数据”。具体哪位用户属于甲公司，另有成员表记录。这里仅处理三张表。

| 表 | 一行代表什么 | 预期行数 |
|---|---|---|
| roles | 一个角色，如 `operations_engineer` | 5 |
| permissions | 一项能力，如 `event:read` | 26 |
| role_permissions | 一对编号，表示该角色有这项能力 | 80 |

这 80 条关系来自 5 × 26 种可能组合。剩下 50 格没有对应授权。后续接口还要核对用户身份、成员是否有效、目标公司和资源归属。没有登记的权限不会自动分给任何角色。

### 从 79 条开始想

想象你用 JS 的 Set 保存“角色 + 权限”的组合，把清单中的每一项都 add 一遍。已有项不会重复，看起来就像 MySQL 只在没有相同键时插入。这个类比只讲去重，JS 的 Set 没有数据库事务，两个数组即使内容相同也可能是不同的键。

现在库里有 79 条，恰好少了“运维工程师可以查看事件”。你只知道这条关系缺了，无法从表里看出它是漏写的，还是有人为排查问题主动撤下的。逐行遇到重复就跳过，会跳过 79 条并新增这一条。第二次再运行确实不会多写，但第一次已经把权限给回去了。

**幂等**指同一操作成功后重复执行，最终效果和做一次一样。它本身不能保证第一次写入就是安全的。因此本项目另加一条规则，只有三表全空才可以初始化。有差异先停，查明原因再单独处理。代价是不能用这个命令自动修复半套数据。

```mermaid
flowchart TD
    start["拿到初始化锁，查三张表"] --> match{"整套内容相同吗"}
    match -->|相同| keep["成功，不写入"]
    match -->|不同| empty{"三表全空吗"}
    empty -->|已有数据| stop["冲突退出，保留原状"]
    empty -->|全空| write["写入后回读"]
    write -->|一致| commit["提交"]
    write -->|失败或不一致| rollback["回滚本次事务"]
```

### 顺着真实代码读

摘自 [role_seed.py 的 seed_roles](../../../backend/app/services/role_seed.py#L70-L85)。输入 factory 是能创建数据库会话的对象。以下保留原语句与缩进，替换了讲解注释。脚本收到 True 表示已提交，False 表示已经一致，两种都成功。

```python
    # 按约定生成三组集合，包含角色信息、权限含义和允许的组合。
    expected = expected_catalog()
    # begin 创建会话并开启事务。正常离开时提交，异常离开时撤销这批写入。
    async with factory.begin() as session:
        # await 像 JS 的 await，等数据库给出结果。另一个脚本占用锁时返回 False。
        if not await acquire_seed_lock(session):
            # raise 类似 JS 的 throw。此时不继续读写，脚本提示稍后重试。
            raise SeedBusy
        # 查询三表，把数据库里的编号关联成编码组合，便于和清单比较。
        current = await read_catalog(session)
        # 比较集合内容，顺序无关。即使同为 80 条，换掉一条也不相等。
        if current == expected:
            # 提前返回仍会先退出上面的事务上下文。调用者知道本次没新增。
            return False
        # any 看三组集合，只要一个非空就为真。Python 的空集合为假，JS 空数组为真。
        if any(current):
            # 已排除完整一致，此时一定有存量差异。79 条就走这里。
            raise SeedConflict
        # 只有全空能到达这里。写两本字典，用返回的 UUID 写对应关系。
        await insert_catalog(session, expected)
        # 在同一事务里重新查，能看到自己的写入，此时还没有提交。
        if await read_catalog(session) != expected:
            # 复核失败，异常退出，三张表本次新增的数据一起撤销。
            raise SeedConflict
    # 缩进退回到 async with 外。只有数据库成功确认提交才会走到这里。
    return True
```

### 用同一组数据验证

- **第一次**　输入 0、0、0。写入后回读 5、26、80，提交。测试用新连接按[文档矩阵](../../DATA_MODEL.md#36-v1-预置角色与权限矩阵dec-008dec-009dec-014)核对每格，普通查看权存在，跨公司查看权只在平台管理员名下。
- **再执行**　输入 5、26、80，内容完全相同，返回 False。新连接查到原来的编号也没变。即使上次提交时客户端没收到回应，确认目标后也能安全重试。
- **缺少那一条**　另一个测试库直接准备 5、26、79，缺的正是运维工程师的普通查看权。捕获 SeedConflict，再查仍为原先 79 条。多给他跨公司查看权的测试也会失败并保留现场。脚本不会替管理员撤权，发现异常授权仍需及时处置。
- **中途失败**　测试在第三张表写入前主动抛出异常，再查三表全空，重跑成功。另一个用例场景验证并发脚本拿不到锁就退出。锁只协调同一工具，无法阻止任意人工 SQL。

**思考题**　如果仍有 80 条，只把运维工程师的 `event:read` 换成 `event:read:all`，看行数能发现吗？重跑会改回去吗？

**参考答案**　行数不变。两对编码不同，集合对比会失败。库里已有数据，脚本会报告冲突并原样保留。该替换是推演，实测分别覆盖了少一条和多一条。核对权限时要问“谁能做什么”，仅看总数会遗漏换错对象的情况。

**可选练习**　把三组集合换成“只有一个角色，其余为空”，试着说出会抛哪个异常，以及为什么不能把 any 换成 all。

## 为什么在甲公司能管理成员到乙公司却只能查看

**P1-11 · 角色与权限 · 后端服务与 PostgreSQL · 首批授权依据已实测，HTTP 和页面待联验**　[请求入口](../../../backend/app/services/authorization.py#L218) · [数据库证据](../../TEST_PLAN.md#请求级授权上下文验证)

### 两个标签页，同一个小林

小林在甲公司担任 MSSP 管理员，在乙公司是客户查看者。甲和乙就是这里的两个租户。小林开了两个 Vue 标签页，登录身份没变，两个标签分别选择甲和乙。

先看一个容易写错的教学示例。假设前端把所有公司的权限合并到一个数组，再执行 `permissions.includes("member:write")`，小林在两个页面都会得到 true。因为甲授予了这个权限，合并后已经看不出它属于哪家公司。即使乙的页面把按钮隐藏了，后端仍须独立检查请求。

| 小林的请求 | 目标和依据 | 结果 |
|---|---|---|
| 在甲查用户列表 | 甲的管理员角色有 user:read 和 member:read | 允许进入甲的查询范围 |
| 在乙查用户列表 | 乙的查看者缺少上述权限 | AUTHZ_FORBIDDEN |
| 在乙读租户详情 | 乙的查看者有 tenant:read | 允许进入乙的详情范围 |
| 不选公司查用户列表 | 该请求要求平台授权，小林没有 | AUTHZ_FORBIDDEN |

“进入范围”只表示后端已核对谁在操作、目标是什么、依据来自哪里。第 70 轮已用[同范围计数](001-users-tenants.md#为什么用户列表的总数也要检查权限)核对实际用户列表和总数。表中是[服务测试](../../../backend/tests/integration/test_pg_authorization.py#L259)的判断，尚未通过浏览器访问这些接口。

### 后端怎样做一次判断

未来的路由根据操作选定 Operation，传入 Bearer、路径、保留重复项的查询参数和原始 JSON。服务先验身份，再看目标是否合法。给甲的路径附上另一个 tenantId，或者把 tenant_id 藏在嵌套对象里，都会得到 VALIDATION_ERROR。只有服务端确认过的目标才能用于写入。

[仓储](../../../backend/app/repositories/authorization.py#L51)用用户编号、目标租户和 removed_at IS NULL 查当前成员。服务只保留实际授权和预置矩阵都允许的权限。以下摘录来自 [_resolve](../../../backend/app/services/authorization.py#L178-L190)，保留原语句，另加教学注释。

```python
    # 字典把路由操作映射到所需的权限集合，最后按 operation 取出本次那一项。
    required = {
        # 有租户时查成员，要求两个权限。省略目标时只能从平台身份取 user:read。
        Operation.USERS: {"user:read", "member:read"} if tenant_id is not None else {"user:read"},
        # 以下三项分别是查看租户、修改租户、修改成员。
        Operation.TENANT_READ: {"tenant:read"},
        Operation.TENANT_UPDATE: {"tenant:write"},
        Operation.MEMBER_UPDATE: {"member:write"},
    }[operation]
    # local 是本次目标下的 (角色码, 权限集合)，也可能为空。<= 对集合表示“是子集”。
    if local and required <= local[1]:
        # 取元组中第一个值作为角色码，同时记下依据来自成员身份。
        role, via_platform = local[0], False
    # 只有经过核验的平台角色，才有资格单独尝试满足整组条件。
    elif platform and required <= platform[1]:
        role, via_platform = platform[0], True
    # 两边都没凑齐，立即抛出固定错误，后面的写入不会执行。
    else:
        raise ScopeError("AUTHZ_FORBIDDEN")
```

把子集判断翻译成 JS，大致是 `[...required].every(code => localPermissions.has(code))`。这里的 localPermissions 必须只来自当前公司。代码不会把两个集合合并，哪怕两个集合各自只缺一项。

### 小林的管理员权限刚被收回

沿用同一枚令牌。把小林在甲的角色降为查看者，再修改甲会收到 AUTHZ_FORBIDDEN。移除他在甲的成员关系后，他仍是乙的成员，此时再选甲会收到 TENANT_SCOPE_DENIED。以后重新加入甲，要用新的成员编号和本次指定的角色。旧权限不会自动回来。

还有一个时间差。小林准备保存甲的修改时，管理员同时将他从甲移除。[双连接测试](../../../backend/tests/integration/test_pg_authorization.py#L409)让两边分别先拿锁，第三条连接确认另一方确实在等待。

- 移除先提交，修改方等到锁后找不到有效成员，甲的名称保持 alpha。
- 修改先持锁，移除方必须等待。修改提交后名称变为 changed，随后移除生效。再发请求就被拒绝，访问乙仍可用。

这里用一次性测试库中的名称充当观察标记。持锁让检查和写入保持同一个先后顺序，代价是同一租户的敏感操作可能排队。真实业务还需要审计，不能把测试中的直接更新搬到路由里。

**思考题**　小林查甲的用户列表时，假设甲角色只有 member:read，平台角色只有 user:read。两边加起来正好满足要求，可以放行吗？

**参考答案**　不可以。两个角色分别检查都缺少一项，服务应返回 AUTHZ_FORBIDDEN。[缺权对照测试](../../../backend/tests/integration/test_pg_authorization.py#L363)还确认同一平台身份仍能在省略租户时取得平台列表依据，排除了账号整体失效造成的假通过。

## 按钮还在为什么保存会被拒绝

**P1-12 · 角色与权限 · FastAPI 与 PostgreSQL · 测试入口已验，正式接口和页面待验**　[依赖入口](../../../backend/app/api/v1/permissions.py#L83) · [实际请求](../../../backend/tests/integration/test_pg_authorization.py#L641) · [验证记录](../../TEST_PLAN.md#权限依赖与审计验证)

### 先预测一次保存

假设你在 Vue 中用 `v-if="canEdit"` 控制保存按钮。甲公司的管理员打开编辑页后，另一位管理员把他降为查看者。页面没有重新加载，按钮还在，访问令牌也没过期。只检查按钮或登录状态就保存，会把一项已经收回的权限继续交给用户。

[测试](../../../backend/tests/integration/test_pg_authorization.py#L641)用 OTHER 表示这个人，在同一个租户、同一个路径、同一份请求头下观察权限变化。角色是一组权限的名称，tenant:write 是其中一个权限码，TENANT_UPDATE 是这次保存对应的后端操作。每次请求都重新查甲的当前角色。查看者可以读，但没有 tenant:write。

| 只改变甲的成员角色 | 依赖能否调用修改函数 | 测试入口返回 | 数据库审计 |
|---|---|---|---|
| mssp_admin | 能 | 200 | tenant.update 成功 |
| customer_viewer | 不能 | 403 AUTHZ_FORBIDDEN | tenant.update 失败 |

测试用合成名称观察写入。真实页面没有上线。对照中第一次修改后的名字可能已是 changed，单看名字不能证明第二次被拦截，还要查状态码和新增的审计记录。

### 谁决定业务函数能不能执行

[permission_scope](../../../backend/app/services/authorization.py#L344-L355) 先用 _resolve 检查用户、目标与权限，下面是它做出判断后的真实代码。保留原缩进，补入教学注释。denial 为 None 表示尚未发现拒绝原因。

```python
            # is not None 判断是否已有固定错误码。权限不足会走这一侧。
            if denial is not None:
                # 查询若已回滚，就不能再用这笔事务插入记录，后面会另开事务。
                if not rolled_back:
                    # await 等待写入完成。session 是本次会话，evidence 只含核实过的字段。
                    await _record(session, evidence, denial)
            # 只有未被拒绝的请求能进入这里。
            else:
                # 三元表达式记录是哪种身份提供了完整权限。
                evidence.source = "platform" if ctx.via_platform else "member"
                # 本例改租户，保持 None。改成员时才需要读旧角色以便核对变化。
                before = None
                if operation is Operation.MEMBER_UPDATE:
                    before = await _member_role(session, evidence)
                # try 包住执行和写入，以便发生异常时回滚。
                try:
                    # yield 暂停在这里，把会话、已核实范围、请求体交给调用方。
                    yield session, ctx, body
                    # 调用方正常结束后才继续。flush 把待写操作发给数据库，尚未提交。
                    await session.flush()
```

这和 JS 的 await 都会暂停当前函数，但这里的 yield 还把控制权交给了 [async with 内部的 handle](../../../backend/app/api/v1/permissions.py#L92)。它返回成功 JSON 后，服务才能继续写成功审计、提交并关闭连接。拒绝分支不执行 yield，先退出事务提交失败记录，再抛出固定错误，入口把它转为 403。代价是一次被拒的请求也可能需要写库。

```mermaid
sequenceDiagram
    participant A as 权限依赖
    participant D as PostgreSQL
    A->>D: 查询甲的当前角色和权限
    alt 有修改权限
        A->>D: 执行修改并写成功审计
        D-->>A: 提交确认后可返回 200
    else 仅有查看权限
        A->>D: 只写拒绝审计
        D-->>A: 提交确认后可返回 403
    end
```

**思考题**　只把第二次请求的令牌换成同一个人重新登录得到的普通令牌，角色仍为查看者，保存能成功吗？如果拒绝审计也写失败，前端会收到什么？

**参考答案**　仍是 403。重新登录能重新证明身份，不能恢复被收回的 tenant:write。若必需审计失败，返回 503，业务仍未执行。另一个[提交确认丢失的测试](../../../backend/tests/integration/test_pg_authorization.py#L780)也返回 503，但库中已经有修改和一条成功记录。所以客户端不能见到 503 就自动重发写请求。

## 变更记录

- 2027-01-02 · V1.9 · 串联实际用户查询、权限依赖和分页总数，复核源码位置。

- 2027-01-02 · V1.8 · 用同一令牌降权前后的保存请求解释权限依赖和拒绝审计。

- 2027-01-02 · V1.7 · 用同一身份在不同公司查用户解释权限集合与撤权锁序。

- 2026-12-30 · V1.6 · 第 59 轮，用一条缺失的授权解释怎样安全重跑初始化。

- 2026-12-30 · V1.5 · 迁移调用入口供模式 B 和 C 共用，更新原测试位置。

- 2026-12-29 · V1.4 · 同步 0007 引入后的真实写入测试位置。

- 2026-12-29 · V1.3 · 同步 0006 引入后的真实写入测试位置。

- 2026-12-29 · V1.2 · 同步成员表和测试位置，补全 0004 摘录的函数上下文。

- 2026-12-28 · V1.1 · 第 54 轮新增角色关联、联合主键及外键检查，区分表约束和业务授权。

- 2026-12-28 · V1.0 · 第 53 轮，从 0003 的两种唯一性冲突理解权限字典。
