# platform/foundation-common/src/main/java/com/btxt/foundation/common/outbox/OutboxMapper.java

- sha256: 56c51eae5f0dc1d30c0921ac6d288834a57275a3d33b9d46cbb25081e54f56de
- category: code
- loc: 71
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

通用 outbox MyBatis 注解 Mapper：维护 `common_outbox` 事件表，支持插入 NEW 事件、按到期时间/类型拉取待处理事件、标记发布成功、失败退避重试与转 DEAD。

## 关键实现

- `insert`（L14-L25）：status='NEW'、attempts=0、`next_attempt_at=now`，payload 为 JSON 文本。
- `findDue`（L27-L36）：`status='NEW' AND next_attempt_at <= now` 按 id 升序 limit。
- `findDueByType`（L38-L48）：在上者基础上加 `event_type` 过滤（履约取 order.paid、秒杀释放取 order.closed）。
- `markPublished`（L50-L55）：NEW→PUBLISHED，写 published_at 并清空 last_error，条件 `status='NEW'`。
- `markRetry`（L57-L63）：attempts+1、更新下次尝试时间与错误，仍限 NEW。
- `markDead`（L65-L70）：NEW→DEAD、attempts+1、记录错误。
- `OutboxEvent` 字段（L28-L33）：id、aggregateType/aggregateId、eventType、payloadJson、status、attempts、nextAttemptAt。

## 依赖与契约

依赖表 `common_outbox`；由 `OutboxWriter` 写入、`FulfillmentService` 与 `FlashSaleReleaseService` 消费。状态机契约：NEW→PUBLISHED 或 NEW→DEAD，重试期间保持 NEW 并推迟 next_attempt_at。

## 风险与边界

- 拉取（L27-L48）不加锁、不标记占用，多实例或多消费者同时轮询会取到同一事件，去重依赖各自业务侧的 CAS 与 `markPublished` 条件更新。
- `markRetry` 不搬移 next_attempt_at 之外的任何状态（L57-L63），若时钟回拨会立即再次被取到。
- 两个消费者按类型过滤互不重叠（order.paid vs order.closed），但同一类型多实例仍可能重复处理。
