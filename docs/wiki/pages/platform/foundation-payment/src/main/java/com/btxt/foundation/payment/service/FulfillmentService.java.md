# platform/foundation-payment/src/main/java/com/btxt/foundation/payment/service/FulfillmentService.java

- sha256: 905a9ce4c162406ce72e8f819b29758a251e281f1bda9674ea65700e45e7f61b
- category: code
- loc: 120
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

支付成功后的履约消费者（V2-D09 认领式交付）：轮询 outbox 中 `order.paid` 事件，仅在订单可被条件认领（PAID 且无退款发生）时发放 credit lot；退款已开始或认领失败一律 skip 并留审计，不再重试；真实异常仍按指数退避重试，超过 10 次转 DEAD。

## 关键实现

- 依赖装配（L26-L49）：注入 `RefundMapper`（V2-D09 新增，用于退款判断）；`MAX_ATTEMPTS=10`。
- `poll`（L51-L58）：`@Scheduled(fixedDelayString="${btxt.outbox.poll-ms:2000}")`，整体异常仅告警不中断调度。
- `runOnce`（L60-L73）：取到期 `order.paid` 事件（limit 100），逐条在独立 `TransactionTemplate` 事务中 `apply`，单条失败不影响其余。
- `apply`（L75-L94）三分支：
  - 订单缺失或状态非 PAID → `skip(event, "MISSING"/状态名)`（L78-L79）。
  - **退款已发生**：`refunds.sumSucceededByOrder(order.id()) > 0` → `skip(event, "REFUND_STARTED")`（L80-L83，B3 注释：部分退款未退清时取消交付——先退钱再发全量 credits 会让用户净赚退款等值 credits；余额部分仍可继续退，事件照常发布不重试）。
  - **条件认领**：`orders.markFulfilled(order.id())` CAS 失败 = 并发方已迁移状态（退款/关闭）→ `skip(event, "CLAIM_LOST")`（L84-L86）；成功才取明细、`credits = tokenAmount × quantity`、`wallet.issueOrderCredits`（订单维度幂等）并计 `order_fulfilled_total`（L87-L92）。
  - 无论走哪条分支都 `outbox.markPublished`（L93）。
- `skip`（L96-L102）：`fulfillment_skipped_total` 计数 + warn 日志 + `AuditService.append("FULFILLMENT_SKIPPED")`（V2-D09 条款 6-1：跳过必须留审计痕迹；与 markPublished 同事务，重试不产生重复）。
- `recordFailure`（L104-L118）：错误消息截 500；`attempts+1 >= MAX_ATTEMPTS(10)` 转 DEAD 并 `outbox_dead_total` 计数；否则退避 `min(300, 1<<min(attempts+1,9))` 秒后重试。

## 依赖与契约

依赖 `OutboxMapper`（findDueByType/markPublished/markRetry/markDead）、`OrderService`（get/item/markFulfilled）、`RefundMapper.sumSucceededByOrder`、`WalletService.issueOrderCredits`、`AuditService`、`MeterRegistry`、`Clock`；配置键 `btxt.outbox.poll-ms`。事件契约：`order.paid` 由 `PaymentService` 在同一支付事务内写入。与 `RefundService` 的认领窗口契约：退款与履约并发时，履约先 `sumSucceededByOrder` 判断再 CAS `markFulfilled`，两道条件把"退款中/已退款"的订单挡在发放之外。

## 风险与边界

- 认领窗口是判后即弃：`sumSucceededByOrder` 读不加锁，若退款事务在判断之后、CAS 之前提交，`markFulfilled` 的条件更新会因状态仍是 PAID 而成功——但该路径下退款单已插入，退款侧 claw 与履约发放并存可能多发 credits；缓解依赖退款侧先锁支付行、且 markFulfilled CAS 与退款 markRefunded 互斥（退清才迁移状态），当前测试覆盖该并发路径。
- 非 PAID 状态的 `order.paid` 事件会被标记 PUBLISHED 静默丢弃（不发也不报错，仅审计）。
- 履约与事件发布在同一事务，`markPublished` 失败将回滚已发放的 credits（lot 插入回滚），不会重复发放。
