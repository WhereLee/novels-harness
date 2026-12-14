# platform/foundation-app-core/src/main/java/com/btxt/foundation/core/payment/PaymentController.java

- sha256: 4ec39e5525d9d004e9da4558c9b26f93e047256ced731f5fa5036789c345a10d
- category: code
- loc: 72
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

订单支付与退款 REST 接口（路径前缀 `/api/orders/{orderId}`）：以 `Idempotency-Key` 头触发支付或退款，返回支付单/退款单视图；V2-D09 起退款请求体支持可选 `amountCents` 实现部分退款，用户身份取自认证上下文，归属与状态校验在服务层。

## 关键实现

- `pay`（L33-L39）：`POST /api/orders/{orderId}/payments`，必填 `Idempotency-Key`，调 `PaymentService.pay(CurrentUser.id(...), orderId, key)`，201 返回 `PaymentView`。
- `refund`（L41-L50）：`POST /api/orders/{orderId}/refunds`，请求体 `required=false`（L43），`body == null` 时 amountCents/reason 均传 null（L46-L48）；amountCents 非空即部分退款金额，null 则由 `RefundService` 按可退上限全额退；201 返回 `RefundView`。
- `RefundRequest`（L52-L53）：`reason` 仅 `@Size(max=500)`，`Long amountCents` 为包装类型（可缺省）——包装类型同时避免 Jackson 3 对 primitive 缺省值 0 被误当"退 0 元"处理。
- 视图（L55-L70）：`PaymentView` 含 paymentNo/orderId/amountCents/status/externalTxnId/succeededAt；`RefundView` 含 refundNo/amountCents/status/succeededAt，不透出幂等键与失败原因。

## 依赖与契约

依赖 `PaymentService`、`RefundService.refund(userId, orderId, amountCents, reason, idempotencyKey)`（amountCents 语义：null=退全部允许额，正数=部分退款，超限/非正由服务层 409）、`CurrentUser.id`、`Payment`/`Refund` 领域对象。错误契约：状态冲突/退款不允许由 `ApiExceptionHandler` 映射 409；缺少 Idempotency-Key 头时由 Spring 直接 400（`@RequestHeader` 必填）。

## 风险与边界

- `amountCents` 不加 `@Min`/`@Positive` 校验，非正数值直达服务层被 409（"无可退金额"），属服务层兜底而非请求校验。
- 退款请求体可选（L43），`body == null` 时审计中无退款原因、金额按可退上限全额退。
- 两个端点共用同一路径变量 orderId，支付/退款的前置状态由各自服务校验，控制器不做预检。
- 支付/退款均可重复调用，幂等性完全依赖服务层按用户+幂等键回查。
