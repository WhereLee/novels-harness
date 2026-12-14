# platform/foundation-wallet/src/main/java/com/btxt/foundation/wallet/persistence/CreditLotMapper.java

- sha256: 89398b82fba851031251ba4a3429e52269244adf47b75b34fd4ade209f1a533d
- category: code
- loc: 77
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

credit lot（权益批次）MyBatis 注解 Mapper：维护 `wlt_credit_lots`，支持按订单/用户查询、可消费批次列表（FIFO）、原子消费（消费满额自动置 DEPLETED）与退款登记 `addRefunded`（带余量守卫，满额自动置 REFUNDED）。

## 关键实现

- `COLUMNS`（L15-L19）：id/userId/sourceOrderId/grantedCredits/consumedCredits/refundedCredits/status/createdAt，`refunded_credits AS refundedCredits` 已纳入投影。
- `insert`（L21-L29）：status 'ACTIVE'、consumed/refunded 均 0，来源订单维度唯一（`source_order_id`）。
- `findByOrderId`（L31-L32）：按来源订单单行查询，被 `WalletService.issueOrderCredits` 用作订单维度幂等判断、被 `refundCreditsFromLot` 用作退款起点。
- `listByUser`（L34-L35）：按 id 升序全量列出。
- `listConsumable`（L37-L46）：`status='ACTIVE' AND granted_credits - consumed_credits - refunded_credits > 0` 按 id 升序——FIFO 顺序与新余量口径（扣消耗也扣退款）。
- `markRefunded`（L48-L53）：ACTIVE→REFUNDED 的条件更新；V11 部分退款后 `WalletService` 不再调用它，仅保留。
- `consume`（L55-L63）：`consumed += amount`，`IF(granted - consumed - refunded = 0, 'DEPLETED', status)` 条件置 DEPLETED（余量口径同步计入 refunded），仅对 ACTIVE 行生效。
- `addRefunded`（L65-L75）：V11 新增——`refunded_credits += amount`，WHERE 带 `granted - consumed - refunded >= #{amount}` 余量守卫，防超退；扣到余量 0 时 `IF(... = 0, 'REFUNDED', status)` 自动置 REFUNDED，仅对 ACTIVE 行生效。

## 依赖与契约

依赖表 `wlt_credit_lots`（`refunded_credits` 列由迁移 V11 引入，见 `V11__refund_pricing.sql`）；由 `WalletService`（insert/findByOrderId/listByUser/listConsumable/consume/addRefunded）调用。不变量：`consumed + refunded <= granted` 由 `addRefunded` 的 WHERE 守卫与调用方 `take = min(...)` 共同保证（对账服务按 ACTIVE 剩余核对，见 ReconMapper）。

## 风险与边界

- `consume` 本身不限制 `consumed <= granted`（L57-L62），超额消费由调用方 `take = min(remaining, lot.remaining())` 保证（WalletService consumeLotsFifo）。
- `addRefunded` 的守卫依赖行级原子 UPDATE：`WalletService.refundCreditsFromLot` 先校验 `remaining()` 再调用，两者之间的并发消耗由 WHERE 条件兜底，返回 0 时服务层抛 `RefundLotUsedException` 整单回滚。
- `findByOrderId` 假定一订单一条 lot（L31），依赖 `source_order_id` 唯一约束，本文件无唯一索引声明。
- `markRefunded` 现无调用方（整批置 REFUNDED 语义由 `addRefunded` 的满额自动转移承担），成为潜在死代码。
