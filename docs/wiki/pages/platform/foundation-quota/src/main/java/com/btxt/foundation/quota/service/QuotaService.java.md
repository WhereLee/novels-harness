# platform/foundation-quota/src/main/java/com/btxt/foundation/quota/service/QuotaService.java

- sha256: c66cf034fb2f7123bf6dfdc1d7d8e39d4a27fef614decd9640e229c187b053d1
- category: code
- loc: 243
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

额度预留与结算领域服务：受理后按估算额度冻结钱包 credits 并写预留单，按用量计费结算（含预留单、后付费单、迟到用量三类路径），支持释放、过期扫描与幂等重放。

## 关键实现

- 常量（L25-L27）：`JOB_TYPES`={chat,knowledge,profile,probe,eval}、`OUTCOMES`={SUCCESS,CANCELLED,ERROR}、`POSTPAID_PREFIX`="postpaid:"。
- `reserve`（L50-L88）：校验 clientMessageId（≤128，L53）与 sessionId（≤64，L56）及 jobType；幂等键 `reserve:user:session:cmid`（L62-L66）；估算值取 `min(estimate, reserveEstimate)`（L69），冻结额再取 `min(估算, 可用)`（L70），≤0 抛额度不足；`wallet.freezeForReservation` 后插预留单（TTL 分钟，L77-L78），`DuplicateKeyException` 竞态回查返回既有单（L79-L85）。
- `settle`（L90-L137）：`validate` 校验字段（L216-L232）；用量键 `usage:reservationNo` 幂等（L94-L97）；`postpaid:` 前缀走 `wallet.postpaidCharge` 并插用量记录（L100-L109）；普通预留单不存在抛 404 异常（L111-L114）；状态非 RESERVED 时只插用量并 `addLateUnbilled`（L115-L123）；正常路径 `settled=min(actual,reserved)`（L125），调 `wallet.settleReservation`、`markSettled`、`insertUsage`。
- `release`（L139-L155）：非 RESERVED 直接返回；`markReleased` 影响行数 >0 才归还冻结。
- `expireExpired`（L157-L170）：批量 100 条按 `EXPIRED` 释放；`expiryPoll`（L172-L179）按 `btxt.quota.expiry-poll-ms`（默认 60000）调度并吞掉异常。
- `actualCredits`（L194-L204）：取默认定价规则，按 input/output/reasoning/cached 每千 token 累加后向上取整 (n+999)/1000。
- `usageJson`（L206-L214）手工拼 JSON；`idempotentResult`（L185-L192）重放时返回库中已存结果。

## 依赖与契约

依赖 `QuotaMapper`（qt_reservations/qt_usages）、`PricingMapper.findDefault`、`WalletService`（ensureAccount/freezeForReservation/settleReservation/releaseReservation/postpaidCharge）；配置键 `btxt.quota.reserve-estimate`（默认 500，L39）、`btxt.quota.reservation-ttl-minutes`（默认 30，L40）、`btxt.quota.expiry-poll-ms`（L172）。异常映射由 `QuotaExceptions` 提供。

## 风险与边界

- 过期轮询吞掉运行时异常（L176-L178），失败只能靠预留单滞留在 RESERVED 观测。
- 结算金额超过预留时差额记入 `unbilled_credits` 而不扣款（L125-L126、L121），属显式业务选择，但存在收入缺口。
- 定价规则为全局默认单条（L195-L197），未见按 jobType 差异化定价的证据。
