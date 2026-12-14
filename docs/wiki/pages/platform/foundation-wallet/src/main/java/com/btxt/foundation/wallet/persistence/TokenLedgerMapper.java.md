# platform/foundation-wallet/src/main/java/com/btxt/foundation/wallet/persistence/TokenLedgerMapper.java

- sha256: aff4cc5d2cd64983d5993d7dd62bc5b67b25cf6e8eb6230b34b2145a70754dd2
- category: code
- loc: 39
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

额度（credits）类复式记账的持久化：幂等键查重、写交易主记录（状态固定 POSTED）、写借贷分录，并提供全表借贷差额作为平账校验。

## 关键实现

- `countByKey`（L12-L13）：`wlt_token_txns` 上按 `idempotency_key` 计数，供调用方判重。
- `insertTxn`（L15-L21）：7 列写入，`status` 字面量 `'POSTED'`（L17），`ref_type/ref_id` 指向来源单据。
- `lastInsertId`（L23-L24）：取本次插入的 `txn_id`。
- `insertEntry`（L26-L31）：写 `wlt_token_entries(txn_id, account_code, direction, amount_credits)`，分录逐条插入。
- `imbalance`（L33-L38）：`SUM(direction='D') - SUM(direction='C')`，空表由 `COALESCE` 归 0。

## 依赖与契约

与 `PayLedgerMapper` 结构对称，差别仅在表名与金额列（`amount_credits` 为额度数，非分）。表 `wlt_token_txns` 需 `idempotency_key` 唯一约束；`wlt_token_entries.txn_id` 引用主记录。`@Mapper` 由 `MyBatisConfig` 扫描注册，调用方负责事务边界与 `lastInsertId` 的同连接语义。

## 风险与边界

- 与支付账本同构的"先查后插"竞态：本层无锁、无唯一冲突处理，幂等正确性依赖库表约束。
- 无分录批量写入，多账户分录为多次往返，事务窗口内失败需整体回滚（本文件不声明）。
- `imbalance` 全表聚合，无账户/时间维度过滤，只能做整体校验，不能定位差异来源。
- `status` 与 `direction` 均为裸字符串字面量，取值集合只由 SQL 约束，代码层无校验。
