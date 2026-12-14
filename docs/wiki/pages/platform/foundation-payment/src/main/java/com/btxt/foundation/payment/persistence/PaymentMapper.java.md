# platform/foundation-payment/src/main/java/com/btxt/foundation/payment/persistence/PaymentMapper.java

- sha256: 3c01c29ac0391a5493e10454ee93d7d7be8fd60e13b486da5ef8c39ef1c4f06f
- category: code
- loc: 61
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

支付单 MyBatis 注解 Mapper：维护 `pay_payments`，提供 INITIATED 插入（渠道固定 MOCK）、按用户+幂等键与按订单查成功单查询，以及成功/失败两种带状态前置的迁移。

## 关键实现

- `COLUMNS`（L14-L19）：含 paymentNo/orderId/userId/amountCents/channel/status/externalTxnId/idempotencyKey/succeededAt/failedReason/version。
- `insert`（L21-L31）：channel='MOCK'、status='INITIATED'、version 0。
- `findByUserAndKey`（L36-L37）：幂等回查。
- `findSucceededByOrder`（L39-L44）：按 order_id 取最新一条 SUCCEEDED（id 倒序 LIMIT 1）。
- `markSucceeded`（L46-L53）：仅 INITIATED→SUCCEEDED，写入外部单号与成功时间。
- `markFailed`（L55-L60）：仅 INITIATED→FAILED，写入失败原因。

## 依赖与契约

依赖表 `pay_payments`；由 `PaymentService`（insert/findByUserAndKey/markSucceeded）与 `RefundService`（findSucceededByOrder）调用。状态机契约：INITIATED→SUCCEEDED/FAILED，终态不可逆。

## 风险与边界

- `markFailed` 在本仓库可见调用方中未被使用（`PaymentService` 只走成功路径），失败分支为预留能力。
- `findSucceededByOrder` 只取一条（L43），一单多次支付成功后仅最新记录参与退款定位。
- 幂等唯一性依赖 `(user_id, idempotency_key)` 数据库约束，本文件无 DDL 证据。
