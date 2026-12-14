# platform/foundation-payment/src/main/java/com/btxt/foundation/payment/persistence/RefundMapper.java

- sha256: 361b586f6dc90449a13df0994b670f39b51edc7ddab4f24060c13470c207a4f4
- category: code
- loc: 65
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

退款单 MyBatis 注解 Mapper：维护 `pay_refunds`，提供 REQUESTED 插入、按用户+幂等键回查、按支付单/按订单聚合已成功退款金额（V2-D09 起取代按支付单单行查询），以及成功/失败的状态迁移。

## 关键实现

- `COLUMNS`（L14-L18）：refundNo/userId/orderId/paymentId/amountCents/reason/status/idempotencyKey/succeededAt/failedReason/createdAt。
- `insert`（L20-L31）：status 固定 'REQUESTED'，reason 可为 null，created/updated 同 now；金额由服务层写入（部分退款任意金额）。
- `lastInsertId`（L33-L34）：插入后取自增 id，供 `markSucceeded`/`markFailed` 定位。
- `findByUserAndKey`（L36-L37）：幂等回查。
- `sumSucceededByPayment`（L39-L43）：`COALESCE(SUM(amount_cents), 0)` 按 `payment_id` 聚合 SUCCEEDED 退款——`RefundService` 用它计算 `maxMoneyRefund`（多次部分退款累计不得超过支付额）。
- `sumSucceededByOrder`（L45-L49）：按 `order_id` 聚合 SUCCEEDED 退款——`FulfillmentService` 用它判断"退款已发生"并取消交付（认领式履约的 skip 条件）。
- `markSucceeded`（L51-L56）：REQUESTED→SUCCEEDED 并记成功时间。
- `markFailed`（L58-L63）：REQUESTED→FAILED 并记失败原因。
- 旧 `findByPayment` 已删除：一支付单多条部分退款后单行查询不再成立，改为聚合口径。

## 依赖与契约

依赖表 `pay_refunds`；由 `RefundService`（insert/findByUserAndKey/sumSucceededByPayment/markSucceeded）与 `FulfillmentService`（sumSucceededByOrder）调用。状态机契约：REQUESTED→SUCCEEDED/FAILED；同一支付单允许多条 SUCCEEDED 退款（部分退款链），累计金额一致性由 `RefundService` 在 `lockById` 支付行锁内用 `sumSucceededByPayment` 保证。

## 风险与边界

- `sumSucceededByPayment`/`sumSucceededByOrder` 都只统计 SUCCEEDED：REQUESTED 状态的退款（理论上事务提交后立即被 markSucceeded，不应可见）不计入上限，若未来引入异步退款审批，两个聚合都需要带上中间态。
- 聚合读不加锁，正确性依赖 `RefundService` 先 `payments.lockById` 再读的锁序（B2 注释）。
- `markFailed` 在本仓库可见调用方中未被使用，失败恢复路径未闭环。
- Mapper 不校验金额与支付单一致性，上限由服务层负责。
