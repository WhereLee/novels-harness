# platform/foundation-order/src/main/java/com/btxt/foundation/order/service/OrderService.java

- sha256: c849fa450373bae87150dbce5e82eeacbdf11474eafe91ae18db2687bee02a38
- category: code
- loc: 150
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

订单领域服务：创建（含秒杀指定单价重载）、按用户+幂等键查询、归属校验读取、支付/履约/退款状态迁移与超时关单；关单时写 outbox `order.closed` 事件供秒杀释放消费。

## 关键实现

- 创建入口（L33-L42）：`create` 与 `createAtPrice`（可覆盖单价）汇入 `createInternal`。
- `createInternal`（L44-L80）：`requireKey` 校验幂等键非空且 ≤64（L140-L145）；数量 1-10（L47-L49）；`findByUserAndKey` 命中直接返回（L50-L53）；商品须 ACTIVE（L54-L57）；金额缺省 `priceCents*quantity` 且必须为正（L59-L62）；快照 JSON 手工转义 sku/name（L64-L65、L147-L149）；插入后 `DuplicateKeyException` 竞态回查（L69-L75）；`lastInsertId` 取 id 再插明细（L76-L78），明细单价用商品原价。
- `getOwned`（L86-L92）：不存在或 `userId` 不匹配一律 404 语义的 `OrderNotFoundException`。
- 状态迁移（L106-L123）：`markPaid`/`markRefunded` 以 UPDATE 影响行数为 0 抛 `OrderStateConflictException`；`markFulfilled` 返回布尔不抛。
- `closeExpired`（L125-L138）：按 `now-timeoutMinutes` 查过期单（limit 条），逐单 `close` 成功则追加 outbox `order.closed`，payload 仅含 orderId。
- `list`/`get`/`item`（L94-L104）为直通查询。

## 依赖与契约

依赖 `OrderMapper`（ord_orders/ord_order_items，状态机 SQL 均带前置状态条件）、`ProductService.findActive`、`OutboxWriter.append`、`Clock`。outbox 契约：`order.closed` 事件由 Foundation 内部的释放服务按类型消费。`OrderStatus` 枚举见 domain 包。

## 风险与边界

- 订单快照与明细各自写 JSON/行，`lastInsertId` 依赖同连接会话级语义（L76）。
- `createAtPrice` 跳过商品价格校验（L39-L42、L59），调用方（秒杀）须自行保证定价合理。
- 明细单价记录商品原价而非实付单价（L77-L78），秒杀场景下明细与实际金额不一致，仅快照/订单头保留实付金额。
