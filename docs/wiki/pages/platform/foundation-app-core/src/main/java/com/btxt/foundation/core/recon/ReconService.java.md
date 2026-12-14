# platform/foundation-app-core/src/main/java/com/btxt/foundation/core/recon/ReconService.java

- sha256: 18c23e6a465bd4755319e70df2757dd5946dea02f10735b94fc929d2fd6870ce
- category: code
- loc: 83
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

对账服务：执行 7 项账务一致性检查（token 流水平衡、支付流水平衡、用户可用/冻结负债、lot 一致性、应付、结算单与用量计数），把明细 JSON 与 OK/MISMATCH 状态写入 `recon_reports`，并每日定时运行。

## 关键实现

- `run`（L25-L49）：逐项构造 `Check(name, actual, expected)`：
  token 流水 C-D 总额=0（L28）、pay 流水 D-C 总额=0（L29）、USER_CREDIT 科目余额=可用总额（L30-L31）、USER_FROZEN=冻结总额（L32-L33）、ACTIVE lot 剩余=可用+冻结（L36）、SALES_PAYABLE=C-D 净额=成功支付-成功退款（L37-L38）、结算预留数=关联用量数（L39-L40）。
- 判定（L41-L44）：全部相等为 OK，否则 MISMATCH 并 `recon_mismatch_total` 计数。
- 落库（L45-L48）：`diff_json` 存全部检查明细，返回 `Report`（id/runAt/scope/status/diffJson）。
- `daily`（L51-L54）：`@Scheduled(cron="${btxt.recon.cron:0 0 2 * * *}")` 以 scope=daily 运行。
- `toJson`（L60-L72）：手工拼 `{"checks":[{name,ok,actual,expected}]}`；`Check.ok` 为 actual==expected（L74-L78）。

## 依赖与契约

依赖 `ReconMapper`（跨 wlt_token_entries/wlt_pay_entries/wlt_accounts/wlt_credit_lots/pay_payments/pay_refunds/qt_reservations/qt_usages/recon_reports 的只读查询与插入）、`MeterRegistry`、`Clock`。配置键 `btxt.recon.cron`。`@Transactional`（L25）包住读与写。

## 风险与边界

- 每日任务无 try/catch（L52-L54），异常直接抛给调度器，仅日志可见。
- 检查依赖科目方向约定（C/D）与状态字面量（SUCCEEDED/ACTIVE/SETTLED），表数据口径变化会造成误报。
- 读取全表在单事务内执行，数据量大时事务时间与锁范围不可控。
