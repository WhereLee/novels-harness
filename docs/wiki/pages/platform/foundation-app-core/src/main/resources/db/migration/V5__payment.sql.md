# platform/foundation-app-core/src/main/resources/db/migration/V5__payment.sql

- sha256: 2635ba5a640c7824afda448c8e66bd26ed17d75402a142e2eff5a345ca80e450
- category: config
- loc: 51
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

支付域 Flyway 迁移：建支付单、退款单与支付回调三张表（`pay_` 前缀），固化支付/退款状态机、幂等键、外部交易号唯一性与回调重放去重键。

## 关键实现

- `pay_payments`（L1-L20）：`payment_no` 唯一（L16）；`channel ENUM('MOCK')`（L7，当前只有一个模拟渠道）；`status ENUM('INITIATED','SUCCEEDED','FAILED','EXPIRED')`（L8）；`external_txn_id` 可空且唯一键 `uk_pay_payments_ext`（L17）；幂等键 `uk_pay_payments_idem (user_id, idempotency_key)`（L18）；`succeeded_at`/`failed_reason VARCHAR(500)`；`version INT DEFAULT 0`（L13）。
- `pay_refunds`（L22-L40）：`refund_no` 唯一、`uk_pay_refunds_idem (user_id, idempotency_key)`（L37）、`uk_pay_refunds_payment (payment_id)`（L38，一笔支付至多一条退款）、`status ENUM('REQUESTED','SUCCEEDED','FAILED')`（L30）、`reason VARCHAR(500)`、索引 `idx_pay_refunds_order`。
- `pay_callbacks`（L42-L51）：`payment_no`、`external_txn_id`、`payload_sha256 CHAR(64)`、`signature VARCHAR(256)` 可空、`received_at`、`applied BOOLEAN DEFAULT FALSE`（L49）；唯一键 `uk_pay_callbacks_replay (external_txn_id, payload_sha256)`（L50）既是重放去重又是幂等落库键。

## 依赖与契约

`order_id` 逻辑引用 `ord_orders.id`、`payment_id` 引用本表，均无外键。退款时间窗由 `RefundService` 读取 `btxt.payment.refund-window-hours`（默认 168）判定，`WltCreditLots` 的 `REFUNDED` 状态与退款成功联动。`external_txn_id` 唯一但可空：MySQL 允许多个 NULL，因此未回调的支付单不受该约束。

## 风险与边界

- `uk_pay_refunds_payment` 使同一支付无法二次退款，部分退款/多次退款需先改约束，属不可逆收缩点。
- `signature` 可空：回调验签失败或未签名的记录仍可入库（`applied` 由应用置位），验签强度不在 schema 层。
- `channel` 仅 `MOCK`，接入真实渠道必须扩展 ENUM；未发现其他显式风险。
