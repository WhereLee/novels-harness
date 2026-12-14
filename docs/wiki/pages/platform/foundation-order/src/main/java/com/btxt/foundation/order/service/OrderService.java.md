# platform/foundation-order/src/main/java/com/btxt/foundation/order/service/OrderService.java

- sha256: 93acc08c871d4bd23803f2750ff7cc22b5713f41839158fcf025603040dc580e
- category: code
- loc: 151
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

订单领域服务：创建（含秒杀指定单价重载）、按用户+幂等键查询、归属校验读取、支付/履约/退款状态迁移与超时关单；关单时写 outbox `order.closed` 事件供秒杀释放消费。V2-D09 起明细行记录实付单价。

## 关键实现

- 创建入口（L33-L42）：`create` 与 `createAtPrice`（可覆盖单价）汇入 `createInternal`。
- `createInternal`（L44-L80）：`requireKey` 校验幂等键非空且 ≤64（L140-L145）；数量 1-10（L47-L49）；`findByUserAndKey` 命中直接返回（L50-L53）；商品须 ACTIVE（L54-L57）；金额缺省 `priceCents*quantity`、覆盖时用传入值，且必须为正（L59-L62）；快照 JSON 手工转义 sku/name（L64-L65、L147-L149）；插入后 `DuplicateKeyException` 竞态回查（L69-L75）；`lastInsertId` 取 id 再插明细（L76-L78），**明细单价 `amountCents / quantity` 即实付单价**（秒杀折扣价会体现在明细行，不再只记商品原价；整数除法在 quantity 不整除时向下取整，差额留在订单头）。
- `getOwned`（L86-L92）：不存在或 `userId` 不匹配一律 404 语义的 `OrderNotFoundException`；`RefundService` 用它做退款归属校验。
- 状态迁移（L106-L123）：`markPaid`/`markRefunded` 以 UPDATE 影响行数为 0 抛 `OrderStateConflictException`；`markFulfilled` 返回布尔不抛（供 `FulfillmentService` 的条件认领 CAS）。
- `closeExpired`（L125-L138）：按 `now-timeoutMinutes` 查过期单（limit 条），逐单 `close` 成功则追加 outbox `order.closed`，payload 仅含 orderId。
- `list`/`get`/`item`（L94-L104）为直通查询。

## 依赖与契约

依赖 `OrderMapper`（ord_orders/ord_order_items，状态机 SQL 均带前置状态条件）、`ProductService.findActive`、`OutboxWriter.append`、`Clock`。outbox 契约：`order.closed` 事件由 Foundation 内部的释放服务按类型消费。`OrderStatus` 枚举见 domain 包。退款侧契约：`markRefunded` 仅在退清最后一分钱时由 `RefundService` 调用（部分退款不迁移订单状态）。

## 风险与边界

- 订单快照与明细各自写 JSON/行，`lastInsertId` 依赖同连接会话级语义（L76）。
- `createAtPrice` 跳过商品价格校验（L38-L42、L59），调用方（秒杀）须自行保证定价合理；明细单价 `amountCents/quantity` 向下取整，quantity>1 且不整除时明细单价合计 < 订单金额（当前秒杀 quantity 固定 1，不触发）。
- 订单金额必须为正的校验（L60-L62）同时约束覆盖值，秒杀单价下限由 `FlashSaleService` 的 `Math.max(1, ...)` 保证。
