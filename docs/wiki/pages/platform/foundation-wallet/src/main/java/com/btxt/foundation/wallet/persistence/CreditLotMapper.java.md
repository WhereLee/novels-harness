# platform/foundation-wallet/src/main/java/com/btxt/foundation/wallet/persistence/CreditLotMapper.java

- sha256: ae3fd32a16df25df40de1f6d2677aa762d9105c6cf733b758ba7782071c9a700
- category: code
- loc: 59
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

credit lot（权益批次）MyBatis 注解 Mapper：维护 `wlt_credit_lots`，支持按订单/用户查询、可消费批次列表（FIFO）、退款标记与原子消费（消费满额自动置 DEPLETED）。

## 关键实现

- `COLUMNS`（L15-L18）：id/userId/sourceOrderId/grantedCredits/consumedCredits/status/createdAt。
- `insert`（L20-L27）：status 'ACTIVE'、consumed 0，来源订单维度唯一（`source_order_id`）。
- `findByOrderId`（L29-L30）：按来源订单单行查询，被 `WalletService.issueOrderCredits` 用作订单维度幂等判断。
- `listByUser`（L32-L33）：按 id 升序全量列出。
- `listConsumable`（L35-L42）：`status='ACTIVE' AND consumed < granted` 按 id 升序，即 FIFO 消费顺序。
- `markRefunded`（L44-L49）：ACTIVE→REFUNDED 的条件更新。
- `consume`（L51-L58）：`consumed += amount`，用 `IF(consumed+amount >= granted, 'DEPLETED', status)` 条件置 DEPLETED，仅对 ACTIVE 行生效。

## 依赖与契约

依赖表 `wlt_credit_lots`；由 `WalletService`（insert/findByOrderId/listByUser/listConsumable/consume/markRefunded）调用。不变量：sum(consumed) 与账户扣减保持一致（对账服务按 ACTIVE 剩余核对，见 ReconMapper L45-L49）。

## 风险与边界

- `consume` 未限制 `consumed <= granted`（L53-L57），超额消费由调用方 `take = min(remaining, lot.remaining())` 保证（WalletService L214）。
- `findByOrderId` 假定一订单一条 lot（L29），依赖 `source_order_id` 唯一约束，本文件无唯一索引声明。
- 退款只允许未消费批次（服务层判断），本 Mapper 的 `markRefunded` 无剩余额校验。
