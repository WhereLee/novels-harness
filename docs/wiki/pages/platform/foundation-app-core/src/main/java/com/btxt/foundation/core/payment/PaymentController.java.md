# platform/foundation-app-core/src/main/java/com/btxt/foundation/core/payment/PaymentController.java

- sha256: 88d644d29afdb54c2ed68d5401f397c80ce7b6530c9024b67c4b9da757ded4c5
- category: code
- loc: 70
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

订单支付与退款 REST 接口（路径前缀 `/api/orders/{orderId}`）：以 `Idempotency-Key` 头触发支付或退款，返回支付单/退款单视图；用户身份取自认证上下文，归属与状态校验在服务层。

## 关键实现

- `pay`（L33-L39）：`POST /api/orders/{orderId}/payments`，必填 `Idempotency-Key`，调 `PaymentService.pay(CurrentUser.id(...), orderId, key)`，201 返回 `PaymentView`。
- `refund`（L41-L49）：`POST /api/orders/{orderId}/refunds`，请求体 `required=false`（L43），reason 可省略，同样要求幂等键，201 返回 `RefundView`。
- `RefundRequest`（L51-L52）：reason 仅 `@Size(max=500)`，允许为 null。
- 视图（L54-L69）：`PaymentView` 含 paymentNo/orderId/amountCents/status/externalTxnId/succeededAt；`RefundView` 含 refundNo/amountCents/status/succeededAt，不透出幂等键与失败原因。

## 依赖与契约

依赖 `PaymentService`、`RefundService`、`CurrentUser.id`、`Payment`/`Refund` 领域对象。错误契约：状态冲突/退款不允许由 `ApiExceptionHandler` 映射 409；缺少 Idempotency-Key 头时由 Spring 直接 400（`@RequestHeader` 必填）。

## 风险与边界

- 退款请求体可选（L43），`body == null` 时 reason 传 null（L47），审计中无退款原因。
- 两个端点共用同一路径变量 orderId，支付/退款的前置状态由各自服务校验，控制器不做预检。
- 支付/退款均可重复调用，幂等性完全依赖服务层按用户+幂等键回查。
