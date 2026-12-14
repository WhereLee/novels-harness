# platform/foundation-payment/src/main/java/com/btxt/foundation/payment/domain/Refund.java

- sha256: 1674e227e11bdd1cc0e01feb0c545647ede9b0afa17e1dddd0fd4cf3308c990a
- category: code
- loc: 18
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

退款单的领域读模型：以 `record` 表达退款单号、归属用户与订单/支付单、退款金额、原因、状态、幂等键、成功时间与失败原因。

## 关键实现

- 标识与归属（L6-L10）：`id`、`refundNo`、`userId`、`orderId`、`paymentId`。
- 金额与原因（L11-L12）：`amountCents`（分）、`reason`（字符串，来源为用户/运营输入或固定文案）。
- 状态（L13）：`RefundStatus`，取值 `REQUESTED/SUCCEEDED/FAILED`。
- 幂等（L14）：`idempotencyKey`，用于重复退款请求的识别。
- 结果字段（L15-L16）：`succeededAt`（可空）、`failedReason`（可空）。
- 时间（L17）：`createdAt`；与 `Payment` 不同，本记录不含 `version` 乐观锁字段。

## 依赖与契约

依赖 `java.time.LocalDateTime` 与同包 `RefundStatus`。通过 `paymentId` 引用支付单、`orderId` 引用订单，退款额度校验需要回查钱包批次（`WalletExceptions.RefundLotUsedException` / `RefundInsufficientAvailableException` 对应场景），但本记录不携带批次信息。

## 风险与边界

- 无 `version` 字段：退款单的并发更新缺少乐观锁载体，重复处理防护只能依赖状态条件更新与幂等键。
- `REQUESTED → SUCCEEDED/FAILED` 的迁移规则与时间戳一致性不由本类型约束。
- 无退款批次明细（哪些 lot 被回冲），批次追踪依赖流水表而非退款单本身。
- 未发现显式风险（除并发控制载体缺失）。
