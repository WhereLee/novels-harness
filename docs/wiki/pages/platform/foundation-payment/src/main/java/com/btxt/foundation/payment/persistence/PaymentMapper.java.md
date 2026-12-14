# platform/foundation-payment/src/main/java/com/btxt/foundation/payment/persistence/PaymentMapper.java

- sha256: f84590a4fb6c51705ec540e1aff9cf877cb80959d278b3afe9c1ef3cdf6121ee
- category: code
- loc: 65
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

支付单 MyBatis 注解 Mapper：维护 `pay_payments`，提供 INITIATED 插入（渠道固定 MOCK）、按用户+幂等键与按订单查成功单查询、按 id 加行锁（`lockById ... FOR UPDATE`），以及成功/失败两种带状态前置的迁移。

## 关键实现

- `COLUMNS`（L14-L19）：含 paymentNo/orderId/userId/amountCents/channel/status/externalTxnId/idempotencyKey/succeededAt/failedReason/version。
- `insert`（L21-L31）：channel='MOCK'、status='INITIATED'、version 0。
- `lastInsertId`（L33-L34）：插入后取自增 id。
- `findByUserAndKey`（L36-L37）：幂等回查。
- `lockById`（L39-L40）：`SELECT ... WHERE id = #{id} FOR UPDATE`——支付行悲观锁，V2-D09 退款并发控制的核心：`RefundService.refund` 在计算 `maxMoneyRefund = 支付额 - sumSucceededByPayment` 前先锁行，串行化同一支付单的并发退款。
- `findSucceededByOrder`（L42-L47）：按 order_id 取最新一条 SUCCEEDED（id 倒序 LIMIT 1）。
- `markSucceeded`（L49-L56）：仅 INITIATED→SUCCEEDED，写入外部单号与成功时间，version+1。
- `markFailed`（L58-L63）：仅 INITIATED→FAILED，写入失败原因，version+1。

## 依赖与契约

依赖表 `pay_payments`；由 `PaymentService`（insert/findByUserAndKey/markSucceeded）与 `RefundService`（findSucceededByOrder/lockById）调用。状态机契约：INITIATED→SUCCEEDED/FAILED，终态不可逆；`lockById` 要求调用方处于事务中（锁随事务提交/回滚释放），当前唯一调用点在 `RefundService.refund`（@Transactional）内。

## 风险与边界

- `markFailed` 在本仓库可见调用方中未被使用（`PaymentService` 只走成功路径），失败分支为预留能力。
- `findSucceededByOrder` 只取一条（L46），一单多次支付成功后仅最新记录参与退款定位。
- `lockById` 锁不到行（id 不存在）时返回 null 且不加锁——`RefundService` 先经 `findSucceededByOrder` 拿到行再锁，空窗口内支付单被删的场景在本系统不存在（无删除路径），但该语义值得注意。
- 行锁在长事务中会放大锁持有时间：`refund` 事务内还包含钱包 lot 更新与审计写入，退款高峰时同支付单的并发退款将完全串行。
