# platform/foundation-payment/src/main/java/com/btxt/foundation/payment/domain/PaymentStatus.java

- sha256: 548e1518234c423e5c863a5af92ce648eb98cd6576c127df0a7c095c8c88df2c
- category: code
- loc: 5
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

支付单状态枚举：定义 `INITIATED`、`SUCCEEDED`、`FAILED`、`EXPIRED` 四个常量，作为 `Payment.status` 的取值集合，覆盖发起、成功、失败、过期四种终局。

## 关键实现

- 枚举声明（L3）：`public enum PaymentStatus`，包 `com.btxt.foundation.payment.domain`（L1）。
- 常量（L4）：`INITIATED`（已发起）、`SUCCEEDED`（成功）、`FAILED`（失败）、`EXPIRED`（超时失效），同一行声明。
- 无成员：不携带终态判定方法，需调用方按常量名比较。

## 依赖与契约

无 import。被 `Payment` 记录（L12）作为 `status` 字段类型引用。`SUCCEEDED` 与 `Payment.succeededAt`、`FAILED` 与 `Payment.failedReason` 存在语义配对，但非空约束由服务层维护。回调处理时 `INITIATED → SUCCEEDED/FAILED/EXPIRED` 的迁移需保证幂等（重复回调），迁移语句在支付 Mapper 内，本文件不含。

## 风险与边界

- 无"退款中/已退款"状态，退款对支付单状态的影响必须由 `Refund` 聚合表达，跨聚合一致性外置。
- 迁移合法性未声明，`SUCCEEDED` 被改回 `INITIATED` 不会被本类型阻止。
- 四个常量同行书写，后续新增状态时 diff 可读性差、易误改。
- 未发现显式安全风险。
