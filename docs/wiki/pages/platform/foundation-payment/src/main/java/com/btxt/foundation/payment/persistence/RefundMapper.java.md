# platform/foundation-payment/src/main/java/com/btxt/foundation/payment/persistence/RefundMapper.java

- sha256: f3353730a516214e75923b6ba9f5459638595524ca43c194733b9964dd452300
- category: code
- loc: 55
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

退款单 MyBatis 注解 Mapper：维护 `pay_refunds`，提供 REQUESTED 插入、按用户+幂等键/按支付单查询，以及成功/失败的状态迁移。

## 关键实现

- `COLUMNS`（L14-L18）：refundNo/userId/orderId/paymentId/amountCents/reason/status/idempotencyKey/succeededAt/failedReason/createdAt。
- `insert`（L20-L31）：status 固定 'REQUESTED'，reason 可为 null，created/updated 同 now。
- `findByUserAndKey`（L36-L37）：幂等回查。
- `findByPayment`（L39-L40）：按 payment_id 单行查询，被 `RefundService` 用作「同一支付单只退一次」的判据。
- `markSucceeded`（L42-L47）：REQUESTED→SUCCEEDED 并记成功时间。
- `markFailed`（L49-L54）：REQUESTED→FAILED 并记失败原因。

## 依赖与契约

依赖表 `pay_refunds`；由 `RefundService`（insert/findByUserAndKey/findByPayment/markSucceeded）调用。状态机契约：REQUESTED→SUCCEEDED/FAILED；`payment_id` 期望一支付单至多一条退款。

## 风险与边界

- `findByPayment` 未加 LIMIT（L39），若历史数据存在同支付单多条退款会抛多行异常；正确性依赖 `payment_id` 唯一约束（本文件无 DDL 证据）。
- `markFailed` 在可见调用方中未被使用，失败恢复路径未在本仓库闭环。
- 退款金额由服务层固定订单全额写入（L25），Mapper 不校验金额与支付单一致性。
