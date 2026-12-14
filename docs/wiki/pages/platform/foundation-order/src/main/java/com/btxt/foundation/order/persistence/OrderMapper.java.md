# platform/foundation-order/src/main/java/com/btxt/foundation/order/persistence/OrderMapper.java

- sha256: 89a72c2c8dba93ee5e36107cf3643cadf4a97e9b96aff0be0bcf39148e3e2053
- category: code
- loc: 99
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

订单模块 MyBatis 注解 Mapper：维护 `ord_orders` 与 `ord_order_items`，提供插入（含明细）、按 id/用户+幂等键/用户列表查询、超时单扫描，以及带前置状态的支付、履约、退款、关闭状态迁移。

## 关键实现

- `COLUMNS`（L16-L21）：订单列别名，含快照 JSON、状态、幂等键、paid/closed/refunded 时间与 version。
- `insert`（L23-L35）：version 初始 0，created/updated 用同一 now；`lastInsertId`（L37-L38）取自增 id。
- `insertItem`（L40-L49）：明细记录 sku/name/token_amount/quantity/unit_price_cents。
- 查询（L51-L72）：`findById`、`findByUserAndKey`、`listByUser`（id 倒序）、`findExpired`（PENDING_PAYMENT 且 created_at 早于 cutoff，limit）、`findItem`（order_id 限 1 条）。
- 状态迁移（L74-L98）：`markPaid` 仅 PENDING_PAYMENT→PAID；`markFulfilled` 仅 PAID→FULFILLED；`markRefunded` PAID/FULFILLED→REFUNDED；`close` CREATED/PENDING_PAYMENT→CLOSED；全部带 `version = version + 1` 并返回影响行数。

## 依赖与契约

纯注解 SQL，依赖 `ord_orders`/`ord_order_items` 表结构；由 `OrderService` 调用并以影响行数判定状态冲突。状态机契约：PENDING_PAYMENT→PAID→FULFILLED→REFUNDED，PENDING_PAYMENT/CREATED→CLOSED。

## 风险与边界

- `findItem` 假设一单一明细（LIMIT 1，L70），多明细订单会丢失其余行。
- `close` 接受 CREATED 状态（L96），但本仓库创建流程只写 PENDING_PAYMENT，CREATED 分支为兼容性预留。
- 幂等唯一性与查询性能依赖 `(user_id, idempotency_key)` 索引；DDL 见 `V4__order.sql`（`UNIQUE KEY uk_ord_orders_idem`，已核对）。
