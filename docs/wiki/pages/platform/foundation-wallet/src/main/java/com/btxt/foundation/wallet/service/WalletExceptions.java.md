# platform/foundation-wallet/src/main/java/com/btxt/foundation/wallet/service/WalletExceptions.java

- sha256: 96e28e4dcb1608656e951bd4672f66185756aa2514dd65b3962ab95ee685d0c7
- category: code
- loc: 25
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

钱包域的业务异常容器：声明"额度不足""退款批次已消耗""可退额度不足"三种失败场景，供扣减与退款流程抛出。

## 关键实现

- 容器（L3-L6）：`final class` + 私有构造，不持有状态。
- `InsufficientCreditsException`（L8-L12）：message 由调用方传入，对应可用额度不足的扣减失败。
- `RefundLotUsedException`（L14-L18）：message 由调用方传入，表示待退款批次已被消耗（对应错误码 `REFUND_LOT_USED`）。
- `RefundInsufficientAvailableException`（L20-L24）：message 由调用方传入，表示可退余额不足（对应 `REFUND_INSUFFICIENT_AVAILABLE`）。
- 三者均为静态嵌套的 `RuntimeException`，无错误码字段、无重载构造。

## 依赖与契约

仅依赖 JDK。与 `WalletService`、`RefundService`（payment 域）的抛出点配套；在 `core.web.ApiExceptionHandler` 中映射为 402/409 系列响应，`ErrorCode` 由处理器选择。异常类型与 `CreditLotStatus`（`ACTIVE/DEPLETED/REFUNDED`）的判定结果配合，但状态判断在服务层。

## 风险与边界

- 无错误码字段：`InsufficientCreditsException` 在不同调用点可能对应"下单扣减"或"退款回冲"两类语义，只能靠 message 区分。
- 两类退款异常语义接近（批次已用 vs 可退不足），客户端需依赖处理器给出的 code 分支，本文件不提供区分依据。
- 全部为运行时异常，未被映射时退化为 500。
- 未发现显式风险。
