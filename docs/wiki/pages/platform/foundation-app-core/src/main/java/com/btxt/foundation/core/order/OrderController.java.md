# platform/foundation-app-core/src/main/java/com/btxt/foundation/core/order/OrderController.java

- sha256: 9e4a9c1a0ea42298b56385d355e96148c588c05e62f9f6a66154d61bf360614c
- category: code
- loc: 61
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

订单 REST 接口：创建订单（数量可省略默认 1，必带 Idempotency-Key）、列出当前用户订单、按 id 读取所属订单；响应使用订单视图，不暴露快照与幂等键。

## 关键实现

- `create`（L32-L39）：`POST /api/orders`，`@Valid` 校验请求体，`quantity == null ? 1 : quantity`（L37），调 `OrderService.create` 后 201 返回视图。
- `list`（L41-L44）：`GET /api/orders` 按当前用户列出（服务内 id 倒序）。
- `get`（L46-L49）：`GET /api/orders/{id}` 调 `getOwned`，非本人订单一律 404。
- `CreateOrderRequest`（L51-L52）：productId @Min(1)，quantity 为 Integer、@Min(1) @Max(10)，可空。
- `OrderView`（L54-L60）：id/orderNo/productId/quantity/amountCents/status/createdAt/paidAt。

## 依赖与契约

依赖 `OrderService`（create/list/getOwned）与 `CurrentUser.id`。错误契约：订单不存在→404、状态冲突→409（见 ApiExceptionHandler L101-L113）；缺少 `Idempotency-Key` 头时 Spring 直接 400。

## 风险与边界

- quantity 的 1-10 范围在 DTO 与 `OrderService` 双重校验，DTO 层限制变更需同步服务层（OrderService L47-L49）。
- 列表查询无分页（L43），订单量大时单响应体增长。
- 控制器不做归属预检，依赖服务层 `getOwned`。
