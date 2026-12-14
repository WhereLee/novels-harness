# platform/foundation-payment/src/main/java/com/btxt/foundation/payment/service/PaymentExceptions.java

- sha256: 5d7d336673351dcc16774f4b2c4a0bfa9934411ac161a2d92e563a4fc91b9e13
- category: code
- loc: 19
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

支付域的业务异常容器：仅声明两种失败场景——支付并发/重复冲突与退款不被允许，供支付与退款服务抛出。

## 关键实现

- 容器（L3-L6）：`final class` + 私有构造，纯命名空间。
- `PaymentConflictException`（L8-L12）：继承 `RuntimeException`，message 由调用方提供，用于支付状态冲突或幂等键重复。
- `RefundNotAllowedException`（L14-L18）：继承 `RuntimeException`，message 由调用方提供，用于不满足退款条件（如未支付、超时窗、已退款）。
- 无错误码字段、无附加属性、无重载构造。

## 依赖与契约

仅依赖 JDK，无 import。抛出点为 `PaymentService` 与 `RefundService`；在 `core.web.ApiExceptionHandler` 中由集中映射决定 HTTP 状态与 `ErrorCode`（如 `STATE_CONFLICT`）。异常语义粒度较粗，同一类型覆盖多种原因，具体原因通过 message 传递。

## 风险与边界

- 只有两个异常类型承载整个支付/退款域的失败语义，客户端无法仅凭类型区分"重复支付"与"状态非法"。
- message 由调用方拼装，可能包含内部单号并直接回显给客户端。
- 无错误码字段，处理器映射与异常类型强耦合，新增类型必须同步修改处理链。
- 未发现显式风险。
