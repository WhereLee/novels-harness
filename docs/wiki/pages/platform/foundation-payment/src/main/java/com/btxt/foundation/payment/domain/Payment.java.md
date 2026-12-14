# platform/foundation-payment/src/main/java/com/btxt/foundation/payment/domain/Payment.java

- sha256: b9bedafbff012c90ba05f1b3fcd3d20748e0445599227d3903e5b866ebb89652
- category: code
- loc: 19
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

支付单的领域读模型：以 `record` 表达支付流水号、关联订单与用户、金额、渠道、状态、外部交易号、幂等键、成功时间、失败原因与版本。

## 关键实现

- 标识（L6-L9）：`id`、`paymentNo`（支付单号）、`orderId`、`userId`。
- 金额与渠道（L10-L11）：`amountCents`（分）、`channel`（字符串，渠道名由调用方约定）。
- 状态（L12）：`PaymentStatus`，取值 `INITIATED/SUCCEEDED/FAILED/EXPIRED`。
- 外部对账（L13）：`externalTxnId`，第三方交易标识。
- 幂等（L14）：`idempotencyKey`。
- 结果字段（L15-L16）：`succeededAt`（可空）、`failedReason`（可空字符串）。
- 并发与时间（L17-L18）：`version` 乐观锁、`createdAt`。

## 依赖与契约

依赖 `java.time.LocalDateTime` 与同包 `PaymentStatus`。字段对应 `payment` 模块 Mapper 的列别名；状态迁移与 `version` 递增在服务层通过条件更新实现。与 `Refund` 通过 `order_id/payment_id` 关联，退款金额校验不在此记录内。

## 风险与边界

- 无构造期不变量：`SUCCEEDED` 与 `succeededAt` 非空、`FAILED` 与 `failedReason` 非空这类一致性无法由本类型保证。
- `channel`、`externalTxnId` 为裸字符串，无枚举/格式约束，渠道扩展不影响编译期检查。
- 状态集合不含"退款中/已退款"，退款维度完全由 `Refund` 承载，跨聚合一致性靠服务层。
- 未发现显式风险（除一致性约束缺失）。
