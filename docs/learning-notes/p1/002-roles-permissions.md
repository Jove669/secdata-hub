# P1 认证、租户与权限 / 角色与权限

> 文档版本：V1.0
> 文档状态：部分实现
> 最后更新：2026-12-28
> 上级索引：[学习地图](../README.md)　｜　[开发计划 · P1-01](../../DEVELOPMENT_PLAN.md#p1-认证租户与权限)

## 为什么权限码唯一还不够

**P1-01 · 数据库 · 已在 PostgreSQL 16 实测**　[权限模型](../../../backend/app/models/permission.py#L9-L17) · [0003 迁移](../../../backend/migrations/versions/0003_roles_permissions.py) · [真实写入](../../../backend/tests/integration/test_pg_migration.py#L199-L247) · [结果和边界](../../TEST_PLAN.md#角色与权限迁移验证)

### 小林能看哪家公司的日志

安全团队同时服务甲、乙两家公司，每家公司在平台里叫一个租户。按项目设计，平台先接收防火墙日志，再把各设备不同的字段整理成统一的事件，最后转发给对应公司的分析系统。小林也能通过 Vue 管理台查事件。要防止甲公司的人员看到乙公司的记录，后端得知道小林在目标公司负责什么、具体能做哪些操作。

**角色**表示一组职责，例如运维工程师。**权限**表示允许做的一件事，例如查看事件。程序用一段稳定的字符串标识这件事，叫权限码，例如 `event:read`。角色表、权限表就像两张字典，先把可用的名称和含义登记清楚。

```mermaid
flowchart TD
    ui["Vue 选择甲公司，打开事件列表"] --> api["FastAPI 核对小林在甲的身份和权限"]
    api --> member["tenant_members 成员关系 · 待建"]
    member --> role["roles 角色 · 已建表"]
    role --> link["role_permissions 角色权限关系 · 待建"]
    link --> perm["permissions 权限 · 已建表"]
    perm --> decision["后端核对完整权限码和访问范围 · 待实现"]
```

上图只画单租户查询的设计。当前两张字典表是空的，预置数据要到 P1-02 才会写入。下面直接测试权限表，输入是几行合成记录，输出是新记录的 UUID 或数据库拒绝的原因。UUID 可以理解为数据库生成的一串唯一编号。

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

[测试函数 _dictionary_writes](../../../backend/tests/integration/test_pg_migration.py#L199)先写入前三行，再尝试两次错误输入。每个反例失败后都回到尝试前的状态，所以能接着测下一行。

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

## 变更记录

- 2026-12-28 · V1.0 · 第 53 轮，从 0003 的两种唯一性冲突理解权限字典。
