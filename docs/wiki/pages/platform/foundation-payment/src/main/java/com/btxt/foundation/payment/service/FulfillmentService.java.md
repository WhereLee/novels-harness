# platform/foundation-payment/src/main/java/com/btxt/foundation/payment/service/FulfillmentService.java

- sha256: a93ff44f1f230a11716341aa362767fd3f199358d471dfecf8cffcea363af728
- category: code
- loc: 97
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

支付成功后的履约消费者：轮询 outbox 中 `order.paid` 事件，为 PAID 订单按 tokenAmount×quantity 发放 credit lot 并标记 FULFILLED；失败按指数退避重试，超过 10 次转 DEAD。

## 关键实现

- `poll`（L45-L52）：`@Scheduled(fixedDelayString="${btxt.outbox.poll-ms:2000}")`，整体异常仅告警不中断调度。
- `runOnce`（L54-L67）：取到期同类型事件（limit 100），逐条在独立 `TransactionTemplate` 事务中 `apply`，单条失败不影响其余。
- `apply`（L69-L80）：读订单，仅当 `status == PAID` 时取明细、计算 credits、`wallet.issueOrderCredits`（订单维度幂等）、`orders.markFulfilled`、`order_fulfilled_total` 计数；无论是否发放都 `outbox.markPublished`（L79）。
- `recordFailure`（L82-L96）：错误消息截 500；`attempts+1 >= MAX_ATTEMPTS(10)` 转 DEAD 并 `outbox_dead_total` 计数；否则退避 `min(300, 1<<min(attempts+1,9))` 秒后重试。

## 依赖与契约

依赖 `OutboxMapper`（findDueByType/markPublished/markRetry/markDead）、`OrderService`（get/item/markFulfilled）、`WalletService.issueOrderCredits`、`MeterRegistry`、`Clock`；配置键 `btxt.outbox.poll-ms`。事件契约：`order.paid` 由 `PaymentService` 在同一支付事务内写入。

## 风险与边界

- 非 PAID 状态的 `order.paid` 事件会被直接标记 PUBLISHED（L72-L79），即静默丢弃、不发放也不报错。
- `issueOrderCredits` 返回 false（已发放）时仍继续 `markFulfilled`，依赖订单状态 CAS 幂等。
- 履约与事件发布在同一事务，`markPublished` 失败将回滚已发放的 credits（lot 插入回滚），不会重复发放。
