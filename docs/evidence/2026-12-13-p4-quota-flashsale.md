# P4 quota/flashsale 证据（2026-12-13）

- 构建：服务器 `mvn -B -ntp verify` BUILD SUCCESS；core 5/5（QuotaFlashSaleFlowIT、PurchaseFlowIT、CatalogFlowIT、AccountFlowIT、MyBatisMySqlIT），contract 8/8。
- QuotaFlashSaleFlowIT 覆盖：预留幂等（同 clientMessageId 同 reservation_no）；冻结 500；结算按定价规则 2000 prompt + 1000 completion = 4 credits，available 996、frozen 0；重复结算幂等；释放；释放后迟到 usage 只记 unbilled、不再扣款；TTL 过期释放；无余额预留 402；抢购下单幂等；限购 LIMIT_REACHED（并回滚 sold）；售罄 SOLD_OUT；关单 outbox 释放 sold/used 后可再购。
- 修复：`WalletService.settleReservation` 先全额消耗冻结再释放余量导致释放条件失败；改为按 actual 消耗、按 reserved-actual 释放。
- 迁移：V7 quota（`qt_pricing_rules` 含默认规则 input 1/output 2/reasoning 2/cached 0 每 K，`qt_reservations`，`qt_usages`）；V8 flashsale（`fs_activities`/`fs_allocations`/`fs_user_quotas`）。
- 并发安全：售罄用 `UPDATE ... WHERE sold < quota`；限购用条件 `UPDATE fs_user_quotas ... WHERE used < limit`，首次插入冲突后重试条件更新，避免 MySQL CLIENT_FOUND_ROWS 对 ODKU 的影响。
- 日志：服务器 `/root/workspace/foundation-src/mvn-quota.log`。
