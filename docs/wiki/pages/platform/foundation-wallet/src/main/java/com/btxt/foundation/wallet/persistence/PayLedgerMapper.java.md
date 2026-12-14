# platform/foundation-wallet/src/main/java/com/btxt/foundation/wallet/persistence/PayLedgerMapper.java

- sha256: f110e7573e06949ff72df1c27c65283e41a4a80aa3f1d932c908d1deb1edc6aa
- category: code
- loc: 39
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

支付类复式记账的持久化：按幂等键查重、写入交易主记录（状态固定 POSTED）、写入借贷分录，并以全表借贷差额作为平账校验值。

## 关键实现

- `countByKey`（L12-L13）：`SELECT COUNT(*) FROM wlt_pay_txns WHERE idempotency_key = ?`，作为幂等前置检查。
- `insertTxn`（L15-L21）：写 `txn_no,type,ref_type,ref_id,idempotency_key,status,created_at`，`status` 以字面量 `'POSTED'` 硬编码（L17）。
- `lastInsertId`（L23-L24）：紧接插入取 `txn_id`。
- `insertEntry`（L26-L31）：写 `wlt_pay_entries(txn_id, account_code, direction, amount_cents)`，分录逐条插入，无批量方法。
- `imbalance`（L33-L38）：对全表求 `SUM(D) - SUM(C)`，用 `COALESCE(...,0)` 保证空表返回 0。

## 依赖与契约

表 `wlt_pay_txns` 需 `idempotency_key` 唯一约束（本文件只做计数，未依赖唯一冲突）；`wlt_pay_entries.txn_id` 引用主记录。`direction` 取 `D`/`C` 两值，`amount_cents` 为分。`@Mapper` 由 `MyBatisConfig` 扫描；调用方需在同一事务中先 `insertTxn` 再 `insertEntry`，否则 `lastInsertId` 语义被破坏。

## 风险与边界

- 幂等依赖"先 COUNT 再 INSERT"，两步非原子；并发下仍可能重复入账，只有数据库唯一索引才能兜底，本文件未体现。
- 交易状态无参数，恒为 `POSTED`，无法记录失败或撤销态。
- `imbalance` 扫描全表且不分账户/时间窗，数据量增长后性能与语义都会退化；该值只能作为整体健康度指标。
- `direction` 用裸字符串，非法值不会在本层被拒绝。
