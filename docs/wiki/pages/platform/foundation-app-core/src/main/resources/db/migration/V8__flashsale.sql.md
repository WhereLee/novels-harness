# platform/foundation-app-core/src/main/resources/db/migration/V8__flashsale.sql

- sha256: c46bc4ff3cbfa95ace74caf5e8f7c11de9262b53ad32754486705b1838f0472d
- category: config
- loc: 36
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

秒杀域 Flyway 迁移：建活动表、分配表与用户额度表三张表（`fs_` 前缀），以「库存计数 + 乐观锁 + 一单一分配」实现限量折扣购买。

## 关键实现

- `fs_activities`（L1-L15）：`product_id`、`name VARCHAR(100)`、`discount_bp INT`（基点折扣）、`quota INT`（总库存）、`sold INT DEFAULT 0`（L7）、`per_user_limit INT DEFAULT 1`（L8）；`starts_at`/`ends_at DATETIME(3)`；`status ENUM('DRAFT','SCHEDULED','ACTIVE','ENDED')`（L11）；`version INT DEFAULT 0`（L12 乐观锁）。无索引与唯一键。
- `fs_allocations`（L17-L28）：`activity_id`、`user_id`、`order_id`；`status ENUM('ACTIVE','RELEASED')`（L22）；唯一键 `uk_fs_allocations (activity_id, user_id, order_id)`（L25）与 `uk_fs_allocations_order (order_id)`（L26，一单只能有一条分配）；索引 `idx_fs_allocations_activity (activity_id, status)`（L27）。
- `fs_user_quotas`（L30-L36）：复合主键 `(activity_id, user_id)`（L35）、`used INT DEFAULT 0`、`updated_at`。

## 依赖与契约

`product_id` 引用 `cat_products.id`、`order_id` 引用 `ord_orders.id`，均无外键。状态 `SCHEDULED→ACTIVE→ENDED` 的轮转由 `FlashSaleStatusJob` 按 `btxt.flashsale.poll-ms`（默认 30000）驱动；分配释放（`RELEASED`）走 outbox 轮询（`btxt.outbox.poll-ms`）由 `FlashSaleReleaseService` 处理。`per_user_limit` 校验需读 `fs_user_quotas.used`，两表的一致性靠同一事务维护。

## 风险与边界

- `sold` 无 `sold <= quota` 的 CHECK 约束，超卖防线在应用层（乐观锁 + 唯一分配键），数据库不会拦截。
- `fs_user_quotas` 只有 `used` 无 `limit` 副本，活动限额被修改后历史 `used` 语义随之变化。
- 活动状态 ENUM 与调度绑定，新增状态需 ALTER；未发现其他显式风险。
