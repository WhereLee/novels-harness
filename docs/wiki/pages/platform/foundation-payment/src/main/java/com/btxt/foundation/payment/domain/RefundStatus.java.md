# platform/foundation-payment/src/main/java/com/btxt/foundation/payment/domain/RefundStatus.java

- sha256: f6a5c5d728936d6f62fd592c680c6102216982fb020a37428442f5beed28cca6
- category: code
- loc: 5
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

退款单状态枚举：定义 `REQUESTED`、`SUCCEEDED`、`FAILED` 三个常量，作为 `Refund.status` 的取值集合，表达"已申请 → 成功/失败"的单向流程。

## 关键实现

- 枚举声明（L3）：`public enum RefundStatus`，包 `com.btxt.foundation.payment.domain`（L1）。
- 常量（L4）：`REQUESTED`（已受理）、`SUCCEEDED`（退款成功）、`FAILED`（退款失败），同行逗号分隔。
- 无成员：无终态判定、无重试语义，状态判定由服务层用常量比较完成。

## 依赖与契约

无 import。被 `Refund` 记录（L13）作为 `status` 字段类型引用，并与 `Refund.succeededAt`（`SUCCEEDED` 时应有值）、`Refund.failedReason`（`FAILED` 时应有值）语义配对。退款前置条件（批次未消耗、可退额度充足）由 `WalletExceptions` 中两类异常表达，与本枚举无编译期关联。`REQUESTED` 可能停留较久，需外部对账/重试机制推动，本文件不含。

## 风险与边界

- 缺少"退款中/已撤销"状态，`REQUESTED` 同时承担"待处理"与"处理中"两种含义，无法区分卡单与在途。
- 迁移合法性未声明，可从 `SUCCEEDED` 改回 `REQUESTED` 而不被类型阻止。
- 与 `PaymentStatus` 无联动约束：支付单 `SUCCEEDED` 是退款前提，但两枚举彼此独立。
- 未发现显式安全风险。
