# P1 · 登录与刷新记录

> 文档版本：V1.10
> 文档状态：部分实现
> 最后更新：2027-01-02
> 上级索引：[学习地图](../README.md)

## 为什么电脑上的刷新记录不能接到手机上

**P1-01 · 数据库 · PostgreSQL 16 已实测，登录与刷新接口待实现**　[0006 迁移](../../../backend/migrations/versions/0006_refresh_tokens.py#L40-L53) · [模型](../../../backend/app/models/refresh_token.py) · [真实写入测试](../../../backend/tests/integration/test_pg_migration.py#L471) · [测试记录](../../TEST_PLAN.md#刷新令牌迁移验证)

### 小林在两台设备上查看安全日志

小林在电脑上打开 Vue 管理台，过一会儿又在手机上登录同一个账号。按[会话设计](../../API_SPEC.md)，管理台平时用短期的访问令牌请求日志列表。访问令牌过期后，浏览器可以带着刷新令牌申请新凭证，省去再次输入密码的步骤。

每次普通登录都会开启一组刷新记录，项目叫它**令牌族**，用 `family_id` 表示。每次刷新成功，原凭证作废，新凭证接在后面，这叫**轮转**。这里的“电脑”和“手机”只是两次登录的昵称。同一台电脑退出后重登，也会开启新的一组。

```mermaid
flowchart LR
    Vue["Vue 管理台"] -. "刷新请求，待实现" .-> Auth["认证服务"]
    Auth -. "写入旧记录和新记录的关系" .-> DB[("PostgreSQL · refresh_tokens")]
    Test["本轮测试"] -->|"直接写合成数据"| DB
    DB -->|"检查用户是否存在"| Users[("users")]
    DB -->|"检查上一条和下一条属于谁"| DB
```

本轮测试直接把用户编号、登录组编号、摘要和上一条记录编号交给数据库。成功时取回新记录编号，关联错误时数据库拒绝写入。图里的虚线是后续工作。表里只为令牌摘要留了列，类似只保存凭证的指纹。计算摘要仍是认证服务的责任，列名不会帮忙加密或校验输入。

### 先试试只按编号找上一条

用下面的短编号代替测试里的 UUID（数据库中的长编号）。A、B、C 都已存在，D 是小林在电脑上第一次刷新后的新记录。

| 记录 | 用户 | 登录组 | 上一条 parent_id | 下一条 replaced_by_id |
|---|---|---|---|---|
| A | 小林 | 1（电脑） | 空 | D |
| B | 小林 | 2（手机） | 空 | 空 |
| C | 另一账号 | 1（故意复用编号） | 空 | 空 |
| D | 小林 | 1（电脑） | A | 空 |

假设代码写错了，想把 D 的上一条改成 B。下面这段是 **JavaScript 教学反例**。

```js
const parent = rows.find(row => row.id === 'B')
const allowed = parent?.userId === '小林'
```

`find` 找到第一条符合条件的记录，找不到时返回 `undefined`。这里能找到 B，`?.` 读到它的用户确实是小林，结果为 `true`。可它是手机上的记录。只检查用户，会把两次登录的历史接在一起。只检查登录组也不够，C 就是刻意构造的反例。

### 一次核对三个值

把它想成在 MySQL 里检查一组列。**复合外键**要求这几个值在目标表的同一行里一起出现。这里目标表就是自己，所以还叫“自引用”。

下面摘自 [0006 的 upgrade()](../../../backend/migrations/versions/0006_refresh_tokens.py#L40-L46)。Alembic 升级时调用它建表，日常写入由 PostgreSQL 自动检查。保留函数与建表调用的上下文，省略无关参数。

```python
# Alembic 调用这个无参函数。-> None 表示它不返回业务数据。
def upgrade() -> None:
    # 把表名、列和约束交给 Alembic 建表。中间的列定义在此省略。
    op.create_table(
        "refresh_tokens",
        # 下面构造一个约束对象，作为建表参数。它不会去查询某个用户。
        sa.ForeignKeyConstraint(
            # 从 D 这一行取三个值。正确时得到 (A, 小林, 1)。
            ["parent_id", "user_id", "family_id"],
            # 按顺序匹配目标行的三列。第一列查目标的 id，不能再查它的 parent_id。
            ["refresh_tokens.id", "refresh_tokens.user_id", "refresh_tokens.family_id"],
            # op.f 表示已经按规范命名。测试根据名字确认是哪条外键拒绝了写入。
            name=op.f("fk_refresh_tokens_parent_id"),
            # SIMPLE 允许引用列有空值。用户与登录组必填，链首可以不填上一条，是否真是链首由业务判断。
            match="SIMPLE",
            # 一条删除语句结束时若还有引用，就拒绝删除，避免留下断开的历史。
            ondelete="NO ACTION",
        ),
        # 此处还省略了另一方向的外键和撤销原因约束。
    )
```

**为什么表里有主键还要多建一个唯一约束？** 虽然 `id` 已经唯一，PostgreSQL 仍要求被这条外键引用的三列组合有对应的唯一键。因此迁移还声明了 `UNIQUE(id, user_id, family_id)`。代价是多一个索引，需要空间，写入时也要维护。

### 沿着测试走一遍

1. 先插入 A、B、C，上一条都留空。再写 D，数据库查到完整的 `(A, 小林, 1)`，允许插入。接着更新 A，标记已轮转，下一条填 D。两个方向都能对应上。
2. 尝试把 D 的上一条改成 B。数据库要找 `(B, 小林, 1)`，实际只有 `(B, 小林, 2)`。写入被拒，错误码 `23503` 表示外键不满足。
3. 再试 C。数据库要找 `(C, 小林, 1)`，实际是 `(C, 另一账号, 1)`。仍被拒。反向把 A 的下一条改成 B 或 C 也失败。每次失败后测试都回到出错前的状态，最后读回 A 和 D，仍然互相指向对方。
4. 单删 A 会让 D 找不到上一条，单删 D 也会让 A 找不到下一条。两次都失败。一次删除小林第 1 组的两条合成记录则成功，B 和 C 仍在。测试结束会回滚合成数据。

**实测边界**　外键只判断填入的编号能否匹配，不会自动写回另一端，也无法保证没有环。测试能删除合成记录，只说明外键允许这条 SQL。真实清理还需要核对授权、整组到期时间和审计。重放检测已在服务层验证，清理尚未实现，详见[数据设计 §3.4](../../DATA_MODEL.md)和[清理顺序](../../DATA_MODEL.md#清理顺序)。

**思考题**　如果 D 填了正确的上一条 A，但服务忘记把 A 的下一条改成 D，数据库能发现吗？

**参考答案**　不能。D 能匹配 A，而 A 的下一条为空也允许。后端必须在同一笔事务里完成两次写入，核对更新结果，任何一步失败都要一起回滚。事务能保证一起提交，无法替程序补上遗漏的语句。

**可选练习**　再加一条记录 E，代表小林在手机上的第一次刷新。写出 E 的三个引用值，再试着解释为什么不能填 D。

## 为什么第五次输错密码还要提交

**P1-03 · 后端服务与 PostgreSQL · 已实测，HTTP 待联调**　[判定与事务](../../../backend/app/services/login.py#L61-L141) · [写入](../../../backend/app/repositories/login.py#L41-L66) · [并发测试](../../../backend/tests/integration/test_pg_login.py#L303) · [测试记录](../../TEST_PLAN.md#登录凭证与锁定验证)

### 先猜一次数据库里留下了什么

小林连续输错了四次密码。电脑和手机几乎同时又各提交一次错误密码。开始时用户行是 `active / 4 / 版本 1`，另有两条未撤销的刷新记录。测试直接调用 `login(会话工厂, 用户名, SecretStr 包装的密码)`。将来页面只提交用户名和密码，会话工厂由后端提供。

在 Vue 中，收到 HTTP 401 时你可能在 Axios 的 `catch` 里提示重试。把这个习惯搬到后端，容易写出下面的**教学反例**。

```python
async with session.begin():
    await 写入第五次失败和锁定()
    raise 密码错误()
```

`async with` 会在离开代码块时等待事务收尾。异常直接离开这里，SQLAlchemy 会回滚。小林看见错误提示，数据库却又回到 4。再错一次还是 4，永远锁不上。前端的 `catch` 只处理请求结果，管不到后端事务。

### 重点观看这次 return 回到哪里

先看 [`_decide`](../../../backend/app/services/login.py#L74-L85) 的真实代码，下面只加教学注释。调用它之前，服务在线程内完成 Argon2id 核验，再锁住原用户行，检查状态、密码哈希与认证版本。这样做多读一次数据库，节省了持锁等待密码计算的时间。

```python
    # UTC 让本次锁定与撤销使用同一时刻。matched 是密码核验得到的布尔值。
    now = datetime.now(UTC)
    if matched:
        # await 等待 SQL 执行。清零和更新登录时间仍在事务中，后续审计失败可回滚。
        await store.save_success(session, current.id, now)
        # 只把内部结果交回 _attempt。是否必须改密仍由用户行决定。
        return LoginOutcome.SUCCESS

    # current 是等到行锁后读到的状态。用锁前读到的 4 会让两个请求都认为自己排第五。
    count = current.failed_login_count + 1
    # 类似 TypeScript 的 count === 5 ? now : null。None 表示这一次无需锁定。
    locked_at = now if count == 5 else None
    # 传入当前事务、账号编号、新次数和锁定时间。达到 5 时同一条 UPDATE 还会递增版本。
    await store.save_failure(session, current.id, count, locked_at)
    # is not None 判断时间是否存在。前四次直接跳过下面两步。
    if locked_at is not None:
        # 只撤销这个用户尚未撤销的记录。其他用户与旧的 rotated 记录保持原样。
        await store.revoke_on_lock(session, current.id, locked_at)
        # 系统成功执行了锁定，记一条 user.lock 成功审计。
        await record_account_lock(session, current.id)
    # 拒绝用返回值表达。外层还要写 auth.login 失败审计，再提交。
    return LoginOutcome.INVALID_CREDENTIALS
```

顺着 [`_attempt`](../../../backend/app/services/login.py#L107-L141) 看，`outcome = await _decide(...)` 接住结果。下一步 `record_login` 写入匿名失败。离开事务且提交确认后，调用者才拿到拒绝。锁定成功和登录失败可以同时成立，分别回答“系统完成了什么”和“来人是否通过核验”。

### 用同一行数据检查三个分支

| 从 4 次开始 | 独立连接读到的结果 | 调用者拿到什么 |
|---|---|---|
| 这次密码正确，首次改密标记为真 | active，次数 0，版本 1，更新登录时间，刷新记录不增加 | 要求改密的内部结果 |
| 两次错密同时等待 | 第一个提交 locked、5、版本 2，撤销两条。第二个等到锁后先看见 locked。共两条登录失败、一次系统锁定 | 一个错密、一个账号不可用，对应未来的 401、403 |
| 第五次错密，写登录审计时数据库报错 | 回到 active、4、版本 1，刷新记录不变，先写的锁定审计也消失 | 服务不可用，对应未来的 503 |

测试先用第三方事务挡住用户行，查到两个数据库会话都在等锁才放行。无需猜哪台设备先到。还有一种故障要单独看，提交已经发生但调用者没收到确认。这时不能凭异常断言回滚，更不能自动再记一次错密。[故障测试](../../../backend/tests/integration/test_pg_login.py#L378)在提交后注入异常，再开连接核对原记录。真实网络断开和浏览器响应仍待验。

**思考题**　第二个请求发现版本从 1 变成 2。如果先比较版本，再看锁定状态，会给出什么错误结果？

**参考答案**　它会走凭证过时分支，返回普通错密，对应 401。当前用户已经锁定，按契约应得到账号不可用，对应 403。应先判当前状态。若用户仍是 active、只是密码被重置，则旧核验结果不能放行，也不能给新密码加一次错误。

## 密码正确为什么还不能查业务数据

**P1-04 · 后端服务与 PostgreSQL · 签验与用途判断已实测，HTTP 待联调**　[登录签发](../../../backend/app/services/login.py#L117-L141) · [请求认证](../../../backend/app/services/access.py#L119-L150) · [真实库测试](../../../backend/tests/integration/test_pg_login.py#L424) · [实测记录](../../TEST_PLAN.md#访问令牌验证)

### 从小林第一次登录说起

小林输入了正确的初始密码。用户表里是 `active`、认证版本 1、`must_change_password=true`。测试把用户名、密码和独立测试密钥交给 `login_with_access`。服务在锁内确认这三个值，生成有效期 15 分钟的访问令牌，等登录和审计都提交后才返回。令牌里的 `purpose=password_change` 表示这次身份只供改密流程使用。

你在 Vue 里可能先写 `if (mustChangePassword) router.push('/change-password')`。这能引导小林去改密。可是，假如另一个标签页仍停在事件列表，直接发来了查询请求呢？后端如果只检查签名和过期时间，小林就能查到业务数据，强制改密形同虚设。

这里把标签页当作教学场景。实际测试直接调用后端服务，使用同一枚令牌，改变后端指定的动作。页面和 HTTP 路由还没有联调。

### 先核对现在的账号，再判断这次能做什么

```mermaid
flowchart TD
    A[已验签且未过期] --> B{账号仍可用且版本和用途一致吗}
    B -- 否 --> C[拒绝旧令牌]
    B -- 是 --> D{受限令牌请求业务操作吗}
    D -- 是 --> E[拒绝本次操作并要求改密]
    D -- 否 --> F[返回身份，按接口继续判权]
```

数据库查询失败时服务直接报不可用。每次多查一次库，换来锁定后下一次请求就能拒绝旧令牌。普通会话通过这一步，还要单独检查目标租户和操作权限。

### 重点观看两个判断的顺序

下面摘自 [access.py 的 authenticate](../../../backend/app/services/access.py#L137-L150)。`identity` 是验签后得到的身份，`state` 是本次从用户表读到的当前状态。签名保护的是签发时的内容，无法替代对当前状态的查询。

```python
    # 多行 if 的括号让条件可以换行。任意一项成立就进入拒绝分支。
    if (
        # 找不到账号或已软删除时返回 None。or 短路，后面不会读取空对象的属性。
        state is None
        # 只有 active 可用。已锁定和禁用都必须拒绝。
        or state.status != "active"
        # 令牌仍写着 1，库里若已经是 2，说明它属于已失效的版本。
        or state.auth_version != identity.auth_version
        # 用户表的改密要求必须与令牌用途一致，不能让旧令牌自动升级。
        or state.must_change_password != identity.must_change_password
    ):
        # raise 类似 JS 的 throw，后面的动作判断不会继续。接口约定映射为 401。
        raise AccessError("AUTH_TOKEN_REVOKED")
    # action 由后端选择。isinstance 检查枚举类型，避免把前端字符串当成可信动作。
    if not isinstance(action, Action) or (
        # 对受限身份，只有集合内的三个动作能继续。
        identity.must_change_password and action not in _RESTRICTED
    ):
        # 受限用户的身份已经核实。专用异常仍返回原错误码，编号只交给拒绝审计。
        if identity.must_change_password:
            raise RestrictedAccess(identity.user_id)
        # 无效动作不能被默认放行。
        raise AccessError("AUTHZ_FORBIDDEN")
    # 返回身份给后续处理。这里没有授予任何租户角色。
    return identity
```

### 用同一枚令牌检查结果

| 只改变一个条件 | 服务实际返回或抛出 | 页面将来的处理 |
|---|---|---|
| 小林请求查看本人最小信息 | 返回改密标记为真的身份 | 只展示本人必要字段 |
| 换成查询业务，账号仍正常 | `PASSWORD_CHANGE_REQUIRED` | 按 403 引导改密，不刷新 |
| 仍查业务，账号已因连续五次错密被锁定 | `AUTH_TOKEN_REVOKED` | 按 401 清理旧会话，不刷新 |

[受限用途测试](../../../backend/tests/integration/test_pg_login.py#L424-L448)还检查改密、无 Cookie 退出可通过用途判断，退出全部会话会被拒绝。测试读取前后数据库，确认这些判断没有改动账号、审计或刷新记录。有 Cookie 的退出仍需独立校验 CSRF。

**思考题**　假设小林仍拿着受限令牌，用户表的改密标记已经变成 false，版本碰巧没变。他能直接查业务数据吗？

**参考答案**　不能。第一组条件已经发现用途不一致，抛出 `AUTH_TOKEN_REVOKED`。这个[单测](../../../backend/tests/unit/test_access.py#L144)故意只改变标记，用来确认后端没有靠版本检查碰巧通过。真正的改密流程还须递增版本并重新登录，留到后续联验。

## 为什么同一个人登录两次要分成两组

**P1-05 · 登录与刷新记录 · 后端服务与 PostgreSQL · 首发和轮转已实测，HTTP 待验**　[服务源码](../../../backend/app/services/refresh.py#L36-L48) · [登录调用方](../../../backend/app/services/login.py#L122-L141) · [实测记录](../../TEST_PLAN.md#刷新凭证首发验证)

### 一个人，两次普通登录

小林在电脑上登录，又在手机上登录。假设你在 JS 中用一个 Map 存刷新凭证，每次都执行 `map.set(userId, token)`。第一次存入电脑的值，第二次会覆盖它。电脑下次来刷新时，服务就认不出那次登录了。

数据库里给每次普通登录分配一个新的 `family_id`，叫作登录族号。教学示例中，电脑和手机的 `user_id` 都是小林，族号分别记作 A 和 B。电脑每次成功刷新都会产生一条后续记录，仍归 A。若发现电脑的旧凭证被重复使用，才能按“小林和 A”找到这条链，避免误伤手机。代价是要保留历史，不能用新记录覆盖旧记录。

族号标识一次登录延续出的记录，不能当成设备编号。一台电脑重新登录也会新建一族。同一浏览器配置下的两个标签通常共享 Cookie，打开新标签不会自动多一次登录。Vue 页面里的 Map 也无法提供数据库的事务或服务端的安全判断。

### 跟着电脑这一次走

`login_with_access` 在用户行锁内确认密码和账号状态。需要先改密的账号只拿受限访问令牌。普通登录才调用 `issue_initial_refresh`，传入当前数据库会话和用户编号。下方是该函数生成并写入第一条记录的原句，补了教学注释。

```python
    # 32 表示安全随机字节数。转成适合传输的文本后，用 SecretStr 遮住常规显示。
    token = SecretStr(secrets.token_urlsafe(32))
    # 临时取出原文，转为 ASCII 字节。SHA-256 计算摘要，hexdigest 返回十六进制文本。
    digest = sha256(token.get_secret_value().encode("ascii")).hexdigest()
    # 在拿到用户锁后取同一个 UTC 时刻，避免等待行锁消耗凭证有效期。
    issued_at = datetime.now(UTC)
    # await 等仓储完成 SQL。沿用调用方的 session，这里还没提交。
    await insert_record(
        session,
        # 同一个人两次传进来的用户编号相同。
        user_id=user_id,
        # 每调用一次都生成新 UUID，电脑得到 A，手机得到 B。
        family_id=uuid4(),
        # 仅把摘要交给数据库，原文留给本次登录结果。
        digest=digest,
        issued_at=issued_at,
        # timedelta 表示时间间隔，给签发时刻加七天。
        expires_at=issued_at + timedelta(days=7),
    )
    # 返回给登录服务。它还要写成功审计，等提交得到确认才可交付。
    return token
```

`SecretStr` 能减少误打印，不能加密原文。将来浏览器用 HttpOnly Cookie 带回原文，服务可用相同算法计算摘要并精确查找。这里的随机值有 32 字节的随机输入。人选的密码可能很短，仍须用带盐的 Argon2id 验证，不能照搬这一行。

### 把手机这一次换成失败

- **成功**　[两次登录测试](../../../backend/tests/integration/test_pg_login.py#L543)用同一账号调用两次，分别用返回值计算摘要查库。每次新增一行，用户相同、族号不同，有效期都为七天。[另一条连接](../../../backend/tests/integration/test_pg_login.py#L565)在提交前看不到新增记录和成功审计，提交后两者一起出现。
- **失败**　[冲突测试](../../../backend/tests/integration/test_pg_login.py#L589)故意让第二次拿到第一次的随机值。仓储遇到重复摘要不覆盖，插入返回零行。`scalar_one()` 要求恰好一行，零行会抛异常。登录回滚，原族 A 还在，B 没有建立，也不向调用方交付凭证。
- **再看提交时机**　[故障测试](../../../backend/tests/integration/test_pg_login.py#L623)中，成功审计写入失败会撤销同一事务的新增记录。若提交后才丢失确认，记录已存在，调用方仍拿不到凭证。以上都是服务调用结果，尚未用浏览器验证 Cookie。

**思考题**　如果把 `family_id=uuid4()` 换成 `family_id=user_id`，同一个小林登录两次，单查新增行数能发现错误吗？

**参考答案**　不能。两个摘要不同，数据库仍可存两行，但两次登录会被归到同一组。要像测试那样分别查出两行的族号，确认它们不同。否则将来处置电脑的重放时，也会误撤销手机的登录。

## 为什么拒绝第二次刷新还要提交

**P1-05、06 · 登录与刷新记录 · 后端服务与 PostgreSQL · 轮转和重放已实测，HTTP 待验**　[轮转判断](../../../backend/app/services/refresh.py#L77-L88) · [事务入口](../../../backend/app/services/refresh.py#L137) · [实测记录](../../TEST_PLAN.md#刷新轮转与重放验证)

### 一个旧值，两个请求

小林在同一浏览器打开设备和事件两个页面。假设它们都拿着同一份刷新凭证 A 请求续期。A、B 只是示意编号。测试用两个独立的数据库连接模拟这两个请求，没有启动浏览器。

先试最直观的处理。第一个请求把 A 换成 B，第二个发现 A 不能用了，直接报错。问题是，如果第二个请求才是小林发出的，第一个请求拿走的 B 怎么办？后端无法仅凭 A 判断谁是本人。按项目的严格重放规则，同一次登录派生出的 B 也要撤销。代价是两个正常页面重复提交也可能要求小林重新登录。

### 谁先看到什么

未来的刷新接口先检查来源和 CSRF，再调 `rotate`。服务用 A 的摘要定位，先锁用户，再锁 A 并重读。就像 Vue 里两个组件都发出异步请求，`await` 只能让当前函数等结果。另一个请求由数据库行锁挡住，跨进程也生效。

| 时刻 | 先拿锁的请求 | 后拿锁的请求 | 另一条连接能查到什么 |
|---|---|---|---|
| 开始 | 创建 B，回写 A | 等待用户行锁 | 仍只有有效的 A |
| 第一次提交 | 返回新的访问和刷新凭证 | 重新读到 A 已标为 rotated | A 已使用，B 可刷新 |
| 第二次提交 | 已结束 | 返回 REUSED | A 仍为 rotated，B 已标为 reuse_detected，并新增一条失败审计 |

### 读一遍真实判断

[服务文件](../../../backend/app/services/refresh.py#L68)的 `_rotate_locked` 接收当前事务会话、锁内用户和旧记录等参数。以下保留真实语句和缩进，补充教学注释。

```python
    # 在拿到两把锁之后读 UTC 时间，避免沿用排队前的时刻。
    now = datetime.now(UTC)
    # 先看 A 是否轮转过。即使 A 后来过期，仍要识别重放。
    if old.revoked_reason == "rotated":
        # 等数据库撤销同一用户、同一登录族的剩余凭证。此时还没有提交。
        await revoke_family(session, old, now)
        # 沿用同一个 session 写失败审计，和撤销一起生效。
        await record_replay(
            session,
            # 目标从锁内记录取得，不能把持有 A 的人当成已经认证的小林。
            user_id=owner.id,
            family_id=old.family_id,
            # 可信来源 IP 和观测到的 UA 交给审计服务，UA 只保留固定类别。
            peer_ip=peer_ip,
            user_agent=user_agent,
        )
        # 返回拒绝让外层正常提交。这里抛异常会连同撤销、审计一起回滚。
        return Rejected.REUSED
```

`Rejected.REUSED` 是枚举值，表示已经确认的业务结果。外层 `async with session.begin()` 正常退出时提交，提交确认后才把拒绝交给调用方。若写审计时数据库报错，异常离开事务，数据库回滚撤销，服务报告依赖故障。若在提交后丢失确认，不能断言回滚，更不能重试 A。

### 用测试找证据

- [双请求测试](../../../backend/tests/integration/test_pg_login.py#L701)先让两条连接都等在用户行上。放行后恰好一次得到新凭证，一次返回重放。再拿 B 刷新得到 REVOKED。这里撤销的是刷新链，已经签发的访问令牌仍需按账户状态、认证版本和到期时间检查。
- [故障测试](../../../backend/tests/integration/test_pg_login.py#L870)在审计写入时制造 SQL 错误，另一连接看到 B 没有被撤销。改为提交后注入异常时，B 已撤销，审计也在。两次都没有向调用方交付新凭证。

**思考题**　同事把最后一行换成抛异常，并在事务外把异常翻译成同一个 REUSED。只测返回值能看出区别吗？

**参考答案**　看不出。异常穿过事务边界时会触发回滚。要再查 B 的撤销原因和失败审计，并实际用 B 刷新一次。正确实现应查到 reuse_detected 和一条重放审计，B 也不能再换到新凭证。

## 为什么退出电脑后手机还能刷新

**P1-05 · 登录与刷新记录 · 后端服务与 PostgreSQL · 当前登录退出已实测，HTTP 待联调**　[入口](../../../backend/app/services/logout.py#L94) · [写入](../../../backend/app/repositories/refresh.py#L148) · [真实库验证](../../TEST_PLAN.md#登出撤销验证)

### 从两条登录记录开始

小林分别在电脑、手机登录。下面用短编号代替真实 UUID。退出前，电脑的刷新记录是 101，手机的是 202，用户都是 7。两次登录的族号分别为 A 和 B。

如果在 Vue 的列表里用 `rows.filter(row => row.userId !== 7)`，两行都会消失。类似地，SQL 只用 `WHERE user_id = 7` 撤销，会让两台设备都无法续期。用户点的是电脑上的「退出当前登录」。应该只改 101，还要保留这条记录，以便下次识别它已经退出。Vue 的过滤只影响页面，撤销要靠后端写入数据库。

### 服务怎样找到 101

未来的退出接口把 refresh Cookie 和来源、CSRF 检查结果交给 `logout`。有 Cookie 时，即使值为空，也不能改用 Bearer 身份。检查通过后，服务算摘要定位记录，按用户、凭证的顺序加锁，复核当前状态。有效记录才交给 [revoke_current](../../../backend/app/repositories/refresh.py#L150-L164)。下面是这次更新的真实语句，补了教学注释。

```python
    # await 等数据库执行完这条 SQL。session 仍由退出服务管理，还没提交。
    rows = await session.execute(
        # 用 SQLAlchemy 构造 UPDATE，目标表是 refresh_tokens。
        update(RefreshToken)
        # where 中的条件用 AND 连接，必须同时成立。
        .where(
            # current 来自锁内查询。三个编号分别是 101、7、A。
            RefreshToken.id == current.id,
            RefreshToken.user_id == current.user_id,
            RefreshToken.family_id == current.family_id,
            # is_(None) 生成 IS NULL。已经撤销或已被替换的记录不能改写。
            RefreshToken.revoked_at.is_(None),
            RefreshToken.revoked_reason.is_(None),
            RefreshToken.replaced_by_id.is_(None),
            # 取锁后的时间必须早于过期时刻。
            RefreshToken.expires_at > now,
        )
        # 记录撤销时刻和原因，原行仍在。
        .values(revoked_at=now, revoked_reason="logout")
        # 让数据库返回实际更新的行号，避免把零行更新当成成功。
        .returning(RefreshToken.id)
    )
    # 取唯一一行的第一列。零行或多行都抛异常，外层回滚。
    rows.scalar_one()
```

更新成功后，同一个事务还要写 `auth.logout` 审计。等提交确认，调用方才得到 None。后续接口按约定返回 204 并清 Cookie。这里用数据库锁换来确定的执行顺序，代价是同一账号的并发操作可能排队。

### 再走三次

- **正常退出**　[实测](../../../backend/tests/integration/test_pg_login.py#L989)里，电脑用 101 再刷新得到 REVOKED，手机仍能用 202 续期。原 access 的版本没变，未过期时仍通过认证，最多保留 15 分钟。因此前端也要清空内存和对应缓存。
- **重复点击**　第二次拿到 101 时已看到 logout，服务跳过更新。两次退出都完成，审计分别记录撤销和无变化。[并发双退出](../../../backend/tests/integration/test_pg_login.py#L1224)同样只撤销一次。
- **写审计失败**　[故障测试](../../../backend/tests/integration/test_pg_login.py#L1155)里，写完 101 后审计报错，另一条连接仍读到退出前的状态。服务返回依赖故障。若是提交后丢失确认，则变更可能已经生效，不能自动重试。

若刷新先完成，101 已是 rotated，退出改走[严格重放处置](../../../backend/tests/integration/test_pg_login.py#L1107)，撤掉 A 族的后继，B 族不受影响。没有 Cookie 的普通或受限 Bearer 退出只记审计。退出所有设备要撤销本人全部有效刷新凭证，留到 P1-14。

**思考题**　假如实现错误地撤销了用户 7 的所有刷新凭证，只验证电脑退出后不能续期，测试能发现问题吗？

**参考答案**　不能。错误实现也会撤销 101。还要在手机刷新前核对 202 保持原样，再实际用手机的凭证刷新成功。这样才能证明目标设备失效，同时保留其他登录。

## 为什么改密后两台设备都要重新登录

**P1-07 · 登录与刷新记录 · 后端服务与 PostgreSQL · 服务已测，HTTP 与页面待验**　[改密入口](../../../backend/app/services/password_change.py#L138) · [独立库证据](../../TEST_PLAN.md#本人改密验证)

### 小林在电脑上修改密码

沿用上一节的教学数据。小林的用户编号是 7，电脑和手机的访问令牌都写着账户版本 1。电脑用刷新记录 101 续期，手机用 202。现在小林在电脑输入旧密码和新密码。

如果只在 Vue 里清空登录状态，手机仍然能发请求。如果后端只改密码哈希，手机的请求也能通过，因为请求带的是令牌，服务端不会每次再问密码。需要同时回答两个问题。

| 手机接下来的动作 | 服务端查什么 | 提交改密后的结果 |
|---|---|---|
| 带旧 access 请求本人信息 | 令牌版本和 users.auth_version | 1 与 2 不相等，拒绝 |
| 用 202 申请新 access | refresh_tokens 的撤销状态 | 已标为 password_change，拒绝 |

### 等锁以后为什么再查一次

未来的改密接口把 Bearer、新旧密码、服务端密钥和数据库会话工厂交给 `change_password`。服务从令牌确认用户 7，把读到的账户信息保存为快照。释放数据库连接后，在线程中验证旧密码、计算带随机盐的新哈希。此时数据库还没改动，另一个请求可能抢先完成了改密。

想象 Vue 里两个保存请求都基于同一份旧表单。前端可以忽略迟到的响应，却拦不住数据库被第二次覆盖。因此后端要在拿到写锁后重新读取。下面摘自 [_apply](../../../backend/app/services/password_change.py#L72-L84)，保留原语句，另加教学注释。

```python
    # await 等查询完成。lock=True 请求用户行锁，其他改密或刷新可能先完成。
    current = await store.read_user(session, identity.user_id, lock=True)
    # 找不到用户或快照任一字段改变，就放弃先前算出的结果。哈希也参与比较。
    if current is None or current != snapshot:
        # return 提前结束本函数，外层仍须记下拒绝结果。
        return PasswordOutcome.REVOKED
    # 即使数据库完全没变，排队期间令牌也可能过期。
    try:
        # 再验签名、身份和时间。成功时不返回新令牌。
        recheck_token(token, secret, identity)
    # as exc 把捕获的认证异常交给转换函数，调用方只看到固定结果。
    except AccessError as exc:
        return _auth_failure(exc)
    # prepared 有两种类型。若已经是失败枚举，不能把它当哈希写入。
    if isinstance(prepared, PasswordOutcome):
        return prepared
    # 剩下的是包在 SecretStr 里的新哈希。仓储写入它，清除改密标记，版本加一。
    await store.replace_password(session, current, prepared.get_secret_value())
    # 用同一个 session 撤销用户 7 的全部未撤销刷新记录，时间取 UTC。
    await store.revoke_all(session, current.id, datetime.now(UTC))
    # 这是事务内部结果。外层还要写审计并等提交确认。
    return PasswordOutcome.CHANGED
```

这样要多查一次数据库，换来的是算哈希时不必一直占着行锁。查看[仓储写入](../../../backend/app/repositories/password_change.py)时，找出修改版本的那条 UPDATE 和限定用户范围的条件。

### 用相同的两台设备验证

- **成功**　[两台设备测试](../../../backend/tests/integration/test_pg_login.py#L1298)中，版本从 1 变成 2，101 和 202 都失效，其他用户不受影响。调用方在提交后得到 None。旧令牌再次提交也被拒绝。小林用新密码登录才得到普通会话。首次登录的受限用户同样要重新登录。
- **旧密码错误**　输入的新密码符合规则，但旧密码不对。结果是 AUTH_INVALID_CREDENTIALS，版本仍为 1，刷新记录不变，写一条失败审计。即使小林已有四次登录失败，改密失败也不算第五次登录。
- **手机正好在刷新**　[两种顺序](../../../backend/tests/integration/test_pg_login.py#L1409)都用独立连接验证过。若 202 已换成 203，改密会撤销 203 并保留 202 的轮转历史。若改密先提交，202 已失效，根本不会生成 203。真实浏览器如何清理 Cookie 和跨标签通知还没验证。

**思考题**　如果只把 101 和 202 都撤销，忘了把版本从 1 加到 2，测试只检查“手机刷新失败”够吗？

**参考答案**　不够。手机仍可能用尚未过期的版本 1 直接请求本人信息。必须在提交后用旧 access 发起一次新的认证，检查得到 AUTH_TOKEN_REVOKED，再验证新密码登录成功。前者能发现漏改版本，后者能排除误把账户禁用的情况。

## 为什么刷新要先检查请求来自哪里

**P1-08 · 登录与刷新记录 · FastAPI 请求校验与 PostgreSQL · 适配器已测，正式路由和浏览器待验**　[请求入口](../../../backend/app/api/v1/csrf.py#L78) · [实测记录](../../TEST_PLAN.md#请求来源与双提交验证)

### 浏览器知道带什么，服务端还要判断什么

小林在电脑上打开管理台。刷新记录 A 已经换成 B。假如一个请求又带来 A，后端就要决定是否按重放撤销 B。

直观写法是收到 A 立刻查库。问题在于浏览器可能自动带上 Cookie，光凭它无法说明请求由哪个页面发起。假如来路不明的请求也能触发重放处置，小林手里有效的 B 就会被撤销。跨站请求伪造简称 CSRF，利用的正是浏览器自动携带身份凭证的行为。SameSite=Lax 能减少这类请求，仍须核验来源。

下面用教学数据推演。管理台来源是 `https://console.example`。用 C 代指独立的 43 字符随机值，A 和 B 也只是代号。

1. 浏览器按 Cookie 属性自动携带 refresh_token 和 csrf_token。前者有 HttpOnly，Vue 读不到。后者允许页面读取。
2. Vue 取最新的 C 放入 X-CSRF-Token 请求头。其他来源的页面通常读不到这个值。把同一值通过 Cookie 和请求头交来核对，就是双提交。
3. 服务端要检查浏览器给出的 Origin 是否在独立名单里。只有这个头完全缺失，才提取 Referer 中的来源。协议、主机和非默认端口都要吻合。还要核对双提交。两项都通过才允许进入刷新服务。

### 从请求头读到数据库之前

未来的刷新和退出路由将 FastAPI Request 与服务器配置交给适配器。[函数 _check 的末段](../../../backend/app/api/v1/csrf.py#L63-L75)如下，保留源码语句，补充教学注释。上半段已按分号拆分 Cookie 并标记重复或错误合并的字段。

```python
    # dict.get 类似从 JS 对象读属性。没有键时返回 None，空字符串仍是有这个键。
    raw = cookies.get("refresh_token")
    # 条件表达式相当于 JS 的三元表达式。SecretStr 隐藏打印值，内存里仍有原文。
    cookie = SecretStr(raw) if raw is not None else None
    # 第二个参数是缺失时的默认值。空串会在后面的长度检查中被拒绝。
    csrf = cookies.get("csrf_token", "")
    # getlist 保留同名头，后面可以判断到底交了几份。
    headers = request.headers.getlist("x-csrf-token")
    # and 遇到假值就停止。没有唯一的头时不会访问 headers[0]。
    valid = (
        not ambiguous
        and len(headers) == 1
        # fullmatch 要求整个值恰好有 43 个允许的字符。两份相同的空串也过不了。
        and re.fullmatch(r"[A-Za-z0-9_-]{43}", csrf) is not None
        and re.fullmatch(r"[A-Za-z0-9_-]{43}", headers[0]) is not None
        # 使用标准库核对两份值是否相同，减少比较耗时随相同前缀长度变化的影响。
        and secrets.compare_digest(headers[0], csrf)
    )
    # 返回刷新凭证、来源判断、双提交判断。此时尚未查询刷新记录。
    return _Checks(cookie, _trusted_source(request, settings.csrf_origins), valid)
```

`_check` 会分别算出两项判断。刷新入口要求两项都为真。退出入口把判断交给退出服务，因为即使拒绝也必须写失败审计。若只有 Bearer 且确实没有 refresh_token，退出服务不会撤销数据库里的刷新凭证。

### 保持 A 不变再试一次

| 请求 | 可以观察到的结果 |
|---|---|
| 合法来源，A 首次使用，两份 C 一致 | 轮转成功，A 标为 rotated，产生 B |
| 旧 A，来源换成另一网站，两份 C 仍一致 | 拒绝，B 保持有效，无重放审计 |
| 旧 A，合法来源，缺少请求头 | 拒绝，B 仍有效，同样条件用于退出会多一条匿名失败审计 |
| 旧 A，合法来源，两份 C 都正确 | 确认重放，撤销 B，出现一条重放审计 |

[真实库测试](../../../backend/tests/integration/test_pg_login.py#L1544)直接构造请求头并使用真实数据库连接。它能证明拒绝发生在轮转之前，无法证明浏览器真的会按预期写入和发送 Cookie。实际客户端应在成功刷新后读取新值。表里重复提交 A 仅用于对照测试。

**思考题**　如果 Origin 明确写着其他网站，Referer 却来自管理台，两份 C 也相同，能让请求进入刷新服务吗？只检查“没有拿到新令牌”够吗？

**参考答案**　不能。Origin 已存在，不能再用 Referer 覆盖它。只看没拿到令牌也不够，真正的重放同样拿不到新令牌。还要核对错误码是 CSRF_TOKEN_INVALID、B 没被撤销、重放审计没有增加。

## 变更记录

- 2027-01-02 · V1.10 · 更新用途判断源码和受限身份审计说明。

- 2027-01-01 · V1.9 · 用同一枚已轮转凭证解释来源、双提交与重放处置的顺序。

- 2027-01-01 · V1.8 · 用两台设备解释改密后的访问令牌与刷新凭证失效。

- 2027-01-01 · V1.7 · 用电脑和手机两次登录解释当前退出、重复退出与回滚。

- 2026-12-31 · V1.6 · 用两个请求解释拒绝重放为何要提交，更新首发和登录测试入口。

- 2026-12-31 · V1.5 · 用同一用户的两次登录解释刷新首发、分族与提交。

- 2026-12-31 · V1.4 · 用一枚受限令牌讲解失效与越界，更新登录代码位置。

- 2026-12-31 · V1.3 · 用同一用户两次并发错密解释登录拒绝、锁定撤销和回滚。

- 2026-12-30 · V1.2 · 迁移调用入口供模式 B 和 C 共用，更新原测试位置。

- 2026-12-29 · V1.1 · 同步 0007 引入后的真实写入测试位置。

- 2026-12-29 · V1.0 · 第 56 轮用两次登录解释复合自引用与数据库验证边界。
