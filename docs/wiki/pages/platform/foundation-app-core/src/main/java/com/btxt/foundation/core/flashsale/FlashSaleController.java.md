# platform/foundation-app-core/src/main/java/com/btxt/foundation/core/flashsale/FlashSaleController.java

- sha256: 917f736be1a89dc0cc90fdcb037abef0949286e87d12d9b9aacf8376ecb20121
- category: code
- loc: 89
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

秒杀 REST 接口：管理员创建活动、查询在售活动列表与单个活动、以 `Idempotency-Key` 头发起秒杀下单；请求体用 Jakarta 校验注解约束，响应使用只读视图记录。

## 关键实现

- `create`（L36-L41）：`POST /api/admin/flashsales`，`@Valid` 校验后调 `FlashSaleService.create`，201 返回 `ActivityView`。
- `list`（L43-L46）：`GET /api/flashsales`，仅返回 `listActive`（ACTIVE 且未结束）。
- `get`（L48-L51）：`GET /api/flashsales/{id}`，不存在由服务抛 404 异常。
- `purchase`（L53-L59）：`POST /api/flashsales/{id}/orders`，必填头 `Idempotency-Key`，用户身份取 `CurrentUser.id(authentication)`，201 返回订单摘要。
- `CreateActivityRequest`（L61-L69）：productId ≥1、name @NotBlank ≤100、discountBp 0-10000、quota/perUserLimit ≥1、startsAt/endsAt @NotNull。
- `ActivityView`（L71-L80）：透出 sold 与 status；`FlashOrderView`（L82-L88）：id/orderNo/productId/amountCents/status。

## 依赖与契约

依赖 `FlashSaleService`（create/listActive/get/purchase）、`CurrentUser.id`、`Activity`/`Order` 领域对象。权限契约：`/api/admin/**` 由 `SecurityConfig` 要求 ROLE_ADMIN（L79 见 SecurityConfig）；其余端点需登录。

## 风险与边界

- 管理员权限完全依赖安全过滤器链的路径匹配（`/api/admin/**`），控制器内无二次校验。
- 时间字段为 `LocalDateTime`，JSON 绑定格式与时区口径由全局 Jackson 配置决定，本文件未声明。
- 下单数量恒为 1（L57 透传服务），无批量购买能力。
