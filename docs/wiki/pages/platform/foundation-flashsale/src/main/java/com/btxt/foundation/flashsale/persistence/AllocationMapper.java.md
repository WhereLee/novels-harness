# platform/foundation-flashsale/src/main/java/com/btxt/foundation/flashsale/persistence/AllocationMapper.java

- sha256: 0cfaefc65e1f3a19b005c68a60f2d470fe8e392ce8fac8ede4f5346ca0270df6
- category: code
- loc: 33
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

抢购名额分配的持久化：为"活动-用户-订单"插入分配记录（状态固定 `ACTIVE`），按订单反查分配，并按条件把分配置为 `RELEASED`。

## 关键实现

- `insert`（L14-L19）：写 `fs_allocations(activity_id, user_id, order_id, status, created_at, updated_at)`，`status` 字面量 `'ACTIVE'`（L15），两个时间戳同取 `#{now}`。
- `findByOrderId`（L21-L25）：返回 `Allocation(id, activityId, userId, orderId, status)`，不带 `LIMIT`，隐含"一个订单至多一条分配"。
- `markReleased`（L27-L32）：`SET status='RELEASED' ... WHERE order_id=? AND status='ACTIVE'`，返回影响行数。

## 依赖与契约

映射到 `com.btxt.foundation.flashsale.domain.Allocation`（无 createdAt 字段，故查询不取时间列）。表 `fs_allocations` 需 `order_id` 上唯一/索引以支撑一对一查询。与 `UserQuotaMapper` 协作：释放分配时通常同时 `releaseUsed` 回退用户配额。状态字符串 `ACTIVE/RELEASED` 在本文件内以字面量维护。

## 风险与边界

- `findByOrderId` 无 `LIMIT`，`order_id` 若无唯一约束，重复分配会抛 `TooManyResults`。
- `markReleased` 只允许 `ACTIVE→RELEASED` 单向迁移，返回 0 时调用方需自行判断是否已释放或不存在，本层不报错。
- 无按活动/用户维度的查询，无法从本接口直接统计某活动的分配量。
- 状态取值以裸字符串写死，枚举改名或新增状态需同步改 SQL。
