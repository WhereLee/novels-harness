# platform/foundation-flashsale/src/main/java/com/btxt/foundation/flashsale/persistence/UserQuotaMapper.java

- sha256: 0e88e2f650050bfb8c4b5489290325e74cde23c52de07b8e14cd7b58fa4297cd
- category: code
- loc: 34
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

抢购单用户配额的原子增减：首次占用时插入 `used=1` 的行，后续占用用带条件的 `UPDATE` 自增，释放时用带条件的 `UPDATE` 自减，形成"按行条件更新"的计数模型。

## 关键实现

- `insertInitial`（L12-L17）：插入 `fs_user_quotas(activity_id, user_id, used, updated_at)`，`used` 直接写 `1`（L14），即"首次占用已含本次"。
- `incrementIfBelow`（L19-L25）：`SET used = used + 1 ... WHERE activity_id=? AND user_id=? AND used < #{limit}`，配额判定与自增在同一条语句内完成。
- `releaseUsed`（L27-L33）：`SET used = used - 1 ... WHERE ... AND used > 0`，防止减为负数。
- 三条语句均返回 `int`（影响行数），由调用方据此判断成功与否；本接口不提供任何查询方法。

## 依赖与契约

表 `fs_user_quotas` 需 `(activity_id, user_id)` 唯一约束，否则 `insertInitial` 无法承担"首行"语义。与 `AllocationMapper` 配合：分配成功时占用、释放时回退。调用方必须检查返回值（0 表示已达上限或无可释放）。

## 风险与边界

- `insertInitial` 无 `WHERE` 防重，并发首次请求会撞唯一键并抛数据库异常，本层未把异常转换为"已达上限"。
- `used < limit` 中的 `limit` 由调用方传入，若与活动配置不一致会静默放行或误拒。
- 无读取方法，外部无法查询用户已用次数与剩余配额。
- 接口不携带事务声明，占用与分配写入是否同一事务取决于调用方。
