# platform/foundation-app-core/src/main/java/com/btxt/foundation/core/recon/ReconMapper.java

- sha256: b64c07adcf501ad88f9948e023823927a97449558c3dfbac4580096f1efec641
- category: code
- loc: 80
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

对账只读查询与报告写入 Mapper：跨钱包流水、账户、lot、支付、退款、额度预留/用量表做聚合计数，并把对账结果插入 `recon_reports`、查询最近一次状态。

## 关键实现

- `tokenBalance`（L11-L16）：按科目 code 求 token 流水 C-D 净额。
- `tokenImbalance`（L18-L23）：全表 token 流水 C-D 净额（应为 0）。
- `payImbalance`（L25-L30）：全表支付流水 D-C 净额（借贷方向与 token 相反）。
- `payCreditMinusDebit`（L32-L37）：按科目求支付流水贷-借净额。
- `availableTotal`/`frozenTotal`（L39-L43）：账户表可用/冻结汇总。
- `lotRemaining`（L45-L49）：仅 `status='ACTIVE'` 的 `granted-consumed` 汇总。
- `paymentsSucceeded`/`refundsSucceeded`（L51-L55）：按 SUCCEEDED 状态汇总金额。
- `settledReservations`（L57-L58）与 `settledUsages`（L60-L65）：统计 SETTLED 预留单数与关联用量 JOIN 数。
- 报告写入（L67-L73）与 `lastInsertId`（L75-L76）、`latestStatus`（L78-L79）。

## 依赖与契约

依赖表：`wlt_token_entries`、`wlt_pay_entries`、`wlt_accounts`、`wlt_credit_lots`、`pay_payments`、`pay_refunds`、`qt_reservations`、`qt_usages`、`recon_reports`。由 `ReconService.run` 调用；查询全部 `COALESCE(...,0)` 以空表返回 0。

## 风险与边界

- 聚合无时间/用户过滤（L18-L23、L39-L43），随数据增长全表扫描成本线性上升。
- 口径隐含假设：lot 只在 ACTIVE 时计入剩余（L47），DEPLETED/REFUNDED 不计，需与钱包扣减语义保持一致。
- 检查结果只写报告不做告警闭环，异常发现依赖外部读取 `latestStatus`。
