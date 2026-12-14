# platform/foundation-app-core/src/main/resources/db/migration/V3__wallet.sql

- sha256: 79038b42673de9c74abb8566295d73122265e82c2f527e4cdf4d2c9f25ea4e0d
- category: config
- loc: 69
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

钱包域 Flyway 迁移：建余额账户、积分批次、资金流水（txn+entries）与积分流水（txn+entries）共六张表（`wlt_` 前缀），采用「交易头 + 借贷记分录」的复式记账结构。

## 关键实现

- `wlt_accounts`（L1-L12）：`user_id` 唯一（L9）；`available_credits`/`frozen_credits` 默认 0（L4-L5）；`version` 乐观锁（L6）；CHECK 约束 `ck_wlt_accounts_available`、`ck_wlt_accounts_frozen` 保证两者 `>= 0`（L10-L11）。
- `wlt_credit_lots`（L14-L25）：`source_order_id` 唯一（L23，一单一批次）；`granted_credits`/`consumed_credits`；`status ENUM('ACTIVE','DEPLETED','REFUNDED')`（L20）；索引 `idx_wlt_lots_user (user_id, status)`（L24）。
- `wlt_pay_txns`（L27-L38）：`txn_no` 唯一、`idempotency_key` 唯一（L36-L37），`type`/`ref_type`/`ref_id` 建立业务反向索引，`status VARCHAR(16)`。
- `wlt_pay_entries`（L40-L47）：`direction ENUM('D','C')`（L44，借/贷）、`amount_cents BIGINT`，索引 `idx_wlt_pay_entries_txn`。
- `wlt_token_txns`（L49-L60）与 `wlt_token_entries`（L62-L69）：与资金两表同构，量纲为 `amount_credits`；唯一键 `uk_wlt_token_txns_no`、`uk_wlt_token_txns_idem`。

## 依赖与契约

`source_order_id` 逻辑引用 `ord_orders.id` 但无外键；`wlt_pay_txns.ref_id`/`ref_type` 建立对订单、支付单的反向引用，退款链路（`REFUNDED` 批次）依赖这两处配合。`consumed_credits` 与 `granted_credits` 的大小关系、批次状态切换无数据库约束，由 quota/payment 代码保证。CHECK 约束生效要求 MySQL 8.0.16+（compose 使用 mysql:8.4.13）。

## 风险与边界

- `wlt_pay_entries.account_code VARCHAR(64)` 为自由文本，科目标记无枚举校验，拼写错误不会报错。
- ENUM 状态删除值会截断存量数据；批次 `REFUNDED` 与余额回滚的原子性完全依赖应用事务。
- 六表均无外键，txn 删除会留下孤儿分录；未发现其他显式风险。
