# platform/foundation-app-core/src/main/resources/db/migration/V11__refund_pricing.sql

- sha256: d0531a121a10360383557d3f6cb88c8d02c417ef2551075cb870d2ab9d8a5388
- category: config
- loc: 20
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

V2-D09 部分退款 + 模型定价的结构迁移：为多次部分退款放开 `pay_refunds` 的支付单唯一键、给 `wlt_credit_lots` 增加 `refunded_credits` 列（部分退款 claw）、给 `fs_user_quotas` 增加 `limit_snapshot`（限购快照）并回填，同时为 `qt_pricing_rules` 建模型级唯一键并充值 4 条模型单价种子。

## 关键实现

- 退款键放开（L1）：`pay_refunds` 由唯一键 `uk_pay_refunds_payment` 降级为普通索引 `idx_pay_refunds_payment (payment_id)`——同一支付单允许多条 SUCCEEDED 退款（部分退款链），累计上限改由服务层 `sumSucceededByPayment` 在支付行锁内保证。
- lot 退款列（L3）：`wlt_credit_lots ADD COLUMN refunded_credits BIGINT NOT NULL DEFAULT 0 AFTER consumed_credits`，`CreditLot.remaining()` 与 `CreditLotMapper.addRefunded/listConsumable/consume` 的新余量口径（扣消耗也扣退款）依赖此列。
- 限购快照（L5-L8）：`fs_user_quotas ADD COLUMN limit_snapshot INT NOT NULL DEFAULT 0 AFTER used`，并把存量行一次性回填为对应 `fs_activities.per_user_limit`（UPDATE ... JOIN，L7-L8），保证历史行立即按快照口径判限。
- 定价唯一键（L10）：`qt_pricing_rules ADD UNIQUE KEY uk_qt_pricing_model (provider, model, effective_from)`——同一模型同一生效时刻只允许一条规则，支撑 `PricingMapper.findForModel` 的"取最新一条"语义。
- 模型单价种子（L12-L19）：4 行 active 规则、生效时间 `2026-01-01 00:00:00`——mimo-v2.6-flash 与 deepseek-flash：input 1 / output 2 / reasoning 2 / cached 0（credits 每千 token）；mimo-v2.6-pro 与 deepseek-v4-pro：4 / 8 / 8 / 0。与 V7 的 default/default（1/2/2/0）同构。

## 依赖与契约

被 `CreditLotMapper`（refunded_credits）、`UserQuotaMapper`（limit_snapshot）、`RefundMapper`（payment_id 多行）、`PricingMapper.findForModel`/`QuotaService.actualCredits`/`estimateFor`（模型规则）共同消费；列名与四个 Mapper 的 SQL 字面耦合，改名需同步。种子规则是 `QuotaService.estimateFor`/`actualCredits` 在调用方传 provider+model 时的首选计价依据，未命中模型时回落 V7 的 default/default。种子生效时间早于当前时钟，`effective_from <= now` 过滤不会漏选。

## 风险与边界

- `INSERT` 模型行依赖 `(provider, model, effective_from)` 唯一键不冲突：重复执行不可能（Flyway 单次），但手工重放会撞唯一键报错。
- `fs_user_quotas.limit_snapshot` 回填后仍为 0 的行（activity 已被物理删除的孤儿）会回落到调用方传入的当前 limit（`IF(limit_snapshot > 0, ...)` 分支）。
- 未加 `pay_refunds` 的累计金额 CHECK 或触发器，"多次退款合计 ≤ 支付额"完全由 `RefundService` 的锁+聚合保证；未发现其他显式风险。
