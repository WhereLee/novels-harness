# platform/foundation-app-core/src/main/resources/db/migration/V4__order.sql

- sha256: b6951a4a21db48ce3a50933013b04fbaf72ba709bd6c15ca7d0cfde6454d4e31
- category: config
- loc: 33
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

订单域 Flyway 迁移：建订单主表 `ord_orders` 与明细表 `ord_order_items`，固化订单状态机、幂等键、商品快照与超时扫描索引。

## 关键实现

- `ord_orders`（L1-L21）：`order_no VARCHAR(64)` 唯一（L17）；`user_id`、`product_id`、`quantity INT`、`amount_cents BIGINT`；`product_snapshot_json VARCHAR(2000) NOT NULL`（L6）在下单时冻结商品名/SKU/额度等信息，后续商品改价不影响已下单。
- 状态机（L9）：`status ENUM('CREATED','PENDING_PAYMENT','PAID','FULFILLED','REFUNDED','CLOSED') NOT NULL`，六个状态全部落库。
- 幂等（L18）：`uk_ord_orders_idem (user_id, idempotency_key)`，`idempotency_key VARCHAR(64)`。
- 时间与版本（L11-L16）：`paid_at`/`closed_at`/`refunded_at` 可空；`version INT DEFAULT 0` 乐观锁。
- 索引（L19-L20）：`idx_ord_orders_user (user_id, created_at)`；`idx_ord_orders_timeout (status, created_at)` 支撑按状态+时间的超时关单扫描。
- `ord_order_items`（L23-L33）：`order_id`、`product_id`、`sku`、`name`、`token_amount`、`quantity`、`unit_price_cents`，索引 `idx_ord_order_items_order`。

## 依赖与契约

`product_id` 逻辑引用 `cat_products.id`，`order_id` 逻辑引用主表，均无外键。超时关单由 `OrderTimeoutJob` 按 `btxt.order.timeout-minutes`（默认 15）与 `timeout-poll-ms`（60000）驱动，扫描正是 L20 的复合索引。状态值与 payment/wallet 的联动（支付成功写 `PAID`、履约写 `FULFILLED`、退款写 `REFUNDED`）以 ENUM 字面量为契约。

## 风险与边界

- 状态为 MySQL ENUM：新增/重命名状态必须 `ALTER TABLE`，且发布必须与读取方（payment、flashsale）同步，属不可逆 DDL 点。
- `product_snapshot_json` 上限 2000 字符，快照字段扩张会触发写入失败。
- 幂等键长度 64、粒度为（用户+key），与 `pay_payments` 的 64 长度一致但两张表独立去重，跨表不能互相替代；未发现其他显式风险。
