# platform/foundation-flashsale/src/main/java/com/btxt/foundation/flashsale/service/FlashSaleReleaseService.java

- sha256: 9fb5405c363174f6e196923d64e2b53d8552b9eddf390ebb2e16011f6033040b
- category: code
- loc: 92
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

秒杀释放消费者：轮询 outbox 中 `order.closed` 事件，对存在分配记录的订单释放库存（sold 回退）与用户限购计数，保证超时关单后名额可再次售卖；失败按指数退避重试，超过上限转 DEAD。

## 关键实现

- `poll`（L43-L50）：与履约消费者共用 `btxt.outbox.poll-ms`（默认 2000），异常仅告警。
- `runOnce`（L52-L65）：`findDueByType("order.closed", now, 100)`，逐事件独立事务执行 `apply`，单条失败走 `recordFailure`。
- `apply`（L67-L76）：按 `event.aggregateId()` 查分配；`allocations.markReleased(orderId, now)` 影响行数 >0（CAS）才 `activities.releaseSold` 与 `userQuotas.releaseUsed`；最后 `outbox.markPublished`。
- `recordFailure`（L78-L91）：消息截 500；`attempts+1 >= 10` 转 DEAD 并 error 日志；否则退避 `min(300, 1<<min(attempts+1,9))` 秒。

## 依赖与契约

依赖 `OutboxMapper`、`AllocationMapper.findByOrderId/markReleased`、`ActivityMapper.releaseSold`、`UserQuotaMapper.releaseUsed`、`TransactionTemplate`、`Clock`。事件契约：`order.closed` 由 `OrderService.closeExpired` 写入，payload 只含 orderId，本服务按 orderId 反查分配。

## 风险与边界

- 无分配记录时（非秒杀订单的关单事件）直接标记 PUBLISHED（L70-L75），属正常跳过。
- `releaseSold` 为 `sold>0` 条件递减，若库存已被并发修正可能减到不应减的值，仅靠 `markReleased` 的 CAS 保证每单一次。
- 与履约消费者共用同一轮询间隔与 outbox 表，多实例下均依赖条件更新去重，未见显式抢占锁。
