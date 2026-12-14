# platform/foundation-quota/src/main/java/com/btxt/foundation/quota/service/QuotaService.java

- sha256: b2cd0c200fbef96160b5deaf86f7c067fc5a820125457d7cd3e565bf27185d6f
- category: code
- loc: 319
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

额度预留与软预付结算领域服务：受理后按 token 估算额度冻结钱包 credits 并写预留单；结算按实际用量计价——冻结部分经 `settleReservation` 结清，超出冻结的 overage 通过 `wallet.chargeAvailable` 补扣，仍扣不到的差额记 `unbilled`；覆盖正常预留单、迟到（非 RESERVED）用量与后付费单三类路径，支持释放、过期扫描与幂等重放。

## 关键实现

- 常量与配置（L25-L51）：`JOB_TYPES`={chat,knowledge,profile,probe,eval}、`OUTCOMES`={SUCCESS,CANCELLED,ERROR}、`POSTPAID_PREFIX`="postpaid:"；构造注入 `btxt.quota.reserve-estimate`（默认 500）、`btxt.quota.reserve-max`（默认 2000，L41）、`btxt.quota.reservation-ttl-minutes`（默认 30）。
- `reserve` 两个重载（L53-L99）：短参版委托 token 版传 null/0；完整版校验 clientMessageId（≤128）与 sessionId（≤64）及 jobType；幂等键 `reserve:user:session:cmid`（L73-L77）；估算走 `estimateFor`，冻结额取 `min(估算, 可用)`（L81），≤0 抛额度不足；`wallet.freezeForReservation` 后插预留单（TTL 分钟，L88-L89），`DuplicateKeyException` 竞态回查返回既有单（L90-L96）。
- `settle`（L101-L171）：`validate` 校验字段（L286-L306）；用量键 `usage:reservationNo` 幂等（L105-L108）；`actualCredits` 按 token 计价（L109）。
  - 后付费路径（L111-L121）：`postpaid:` 前缀走 `wallet.postpaidCharge`，charged=false 时 `unbilled=actual`，返回 SettleResult。
  - 迟到路径（L126-L145）：预留单状态非 RESERVED 时只插用量、再按 `late:<reservationNo>` 幂等键 `wallet.chargeAvailable` 补扣（L132-L133），`unbilled = actual - charged`（L134）写入 `addLateUnbilled`（L135）；三个指标：late usage、overage charged、unbilled（L136-L142）。
  - 正常路径（L146-L170）：`settledFrozen = min(actual, reservedCredits)`（L146），`overage = actual - settledFrozen`（L147）；`wallet.settleReservation` 结清冻结部分（L148-L149）；overage>0 时以 `overage:<reservationNo>` 幂等键 `wallet.chargeAvailable` 补扣（L150-L153），`unbilled = overage - chargedOverage`（L154）经 `markSettled` 落库（L155-L156），插用量记录（L157-L161），指标与 `SettleResult("SETTLED", settledFrozen+chargedOverage, unbilled, true)`（L162-L170）。
- `release`（L173-L189）：非 RESERVED 直接返回；`markReleased` 影响行数 >0 才归还冻结。
- `expireExpired`（L191-L204）：批量 100 条按 `EXPIRED` 释放；`expiryPoll`（L206-L213）按 `btxt.quota.expiry-poll-ms`（默认 60000）调度并吞掉异常。
- `actualCredits`（L228-L244）：先取 `findDefault(now)`，命令带 provider/model 时再 `findForModel` 覆盖（L229-L235）；按 input/output/reasoning/cached 每千 token 累加后向上取整 `(n+999)/1000`（L239-L243）。
- `estimateFor`（L246-L269）：按 token 估算预留——有 token 时用默认/模型单价，`promptTokens*input + maxOutputTokens*(output+reasoning)` 向上取整并 `min(..., reserveMax)` 封顶（L259-L261）；无规则回落 `reserveEstimate`；无 token 时 `estimateCredits>0` 则 `min(estimateCredits, reserveMax)`（L266），否则 reserveEstimate。
- `usageJson`（L276-L284）手工拼 JSON；`idempotentResult`（L219-L226）重放时返回库中已存结果（unbilled 取自 `unbilledCredits` 字段）。

## 依赖与契约

依赖 `QuotaMapper`（qt_reservations/qt_usages，含 `addLateUnbilled`/`markSettled` 的 unbilled 字段）、`PricingMapper`（`findDefault`/`findForModel`，均带 `effective_from <= now`）、`WalletService`（ensureAccount/freezeForReservation/settleReservation/releaseReservation/postpaidCharge/chargeAvailable）；配置键 `btxt.quota.reserve-estimate`、`btxt.quota.reserve-max`、`btxt.quota.reservation-ttl-minutes`、`btxt.quota.expiry-poll-ms`。`SettleResult.unbilledCredits` 经 `InternalQuotaController` 暴露给调用方。异常映射由 `QuotaExceptions` 提供。

## 风险与边界

- 过期轮询吞掉运行时异常（L209-L212），失败只能靠预留单滞留在 RESERVED 观测；过期后才到的用量走迟到路径补扣，余额不足部分永远停在 unbilled（收入缺口的显式业务选择）。
- overage 补扣受钱包可用余额限制：`chargeAvailable` 返回实扣数，差值进 unbilled；单笔结算最多回滚一次且两段（冻结结算+补扣）在同一事务，钱包侧异常会整单回滚并重新结算。
- `estimateFor` 在无定价规则且调用方未传 estimateCredits 时固定回落 reserveEstimate（默认 500），低估场景由结算补扣兜底、高估由释放兜底；reserve-max 封顶防止单请求冻结过巨。
- 定价规则按 provider+model 可差异化，但同一时刻每个模型只取一条 active 规则；无缓存，每次计价回源查询。
