# platform/foundation-wallet/src/main/java/com/btxt/foundation/wallet/service/WalletService.java

- sha256: 12915bae137192a565c6f64b25291226aeca4c2a7fc0ae228e6ae3d60f09327e
- category: code
- loc: 260
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

钱包复式记账服务：维护用户可用/冻结 credits 账户、credit lot（权益批次）与 token/pay 两套流水；提供支付入账、退款出账、订单发放、软预付的可用余额扣费（OVERAGE）、部分退款 claw（refundedCredits）、预留冻结/结算/释放与后付费扣费，全部操作按幂等键防重。

## 关键实现

- 科目常量（L19-L24）：`PAY_CLEARING`、`SALES_PAYABLE`、`PLATFORM_ISSUANCE`、`USER_CREDIT`、`USER_FROZEN`、`PLATFORM_REVENUE`。
- `ensureAccount`（L39-L51）：不存在则插入，`DuplicateKeyException` 并发创建时回读。
- `postPaymentSuccess`/`postPaymentRefund`（L65-L83）：以 `payLedger.countByKey` 幂等；`postPayTxn`（L85-L94）金额 ≤0 的校验已前移到最前（L87-L89），通过后才插交易头+一借一贷两条分录。
- `issueOrderCredits`（L96-L109）：`lots.findByOrderId` 已存在返回 false（订单维度幂等）；插 lot 后记 `ISSUE` 流水（PLATFORM_ISSUANCE→USER_CREDIT）并 `addAvailable`。
- `chargeAvailable`（L111-L132）：软预付结算扣费入口——幂等键 `tokenLedger.countByKey` 命中返回 0；`amount<=0` 返回 0（L116-L118）；实际扣 `charge = min(amount, availableCredits)`（L121），上限即用户可用余额，超额部分留给配额层补扣；`consumeAvailable==0` 抛余额不足（L125-L127）；随后 `consumeLotsFifo` 同步扣 lot（L128）；记 `OVERAGE` 流水（refType=reservation、refId=0，USER_CREDIT→PLATFORM_REVENUE，L129-L130）并返回实扣数。
- `refundCreditsFromLot`（L134-L153）：部分退款 claw——lot 不存在抛 `RefundLotUsedException`（L137-L140）；`credits<=0` 或 `> lot.remaining()`（未消耗且未退余额）同样拒绝（L141-L143）；记 `REFUND` 流水（幂等键 `refundcredits:<refundNo>`，USER_CREDIT→PLATFORM_ISSUANCE）后 `subtractAvailable` 扣回可用余额（L147-L149），再 `lots.addRefunded` 把退款额记入 `refunded_credits`（L150-L152），任一条件更新失败抛对应异常整单回滚。
- `freezeForReservation`（L155-L168）：幂等键 `freeze:reservationNo`；条件更新 `freeze` 失败抛额度不足。
- `settleReservation`（L170-L199）：幂等键 `settle:`；actual 必须在 [0,reserved]（L176-L178）；先 `consumeFrozen`、再 `consumeLotsFifo`、再归还差额，终态流水分录 D=USER_FROZEN reserved / C=PLATFORM_REVENUE actual / C=USER_CREDIT released。
- `releaseReservation`（L201-L211）与 `postpaidCharge`（L213-L228）：后者可用余额不足返回 false，不动账。
- `consumeLotsFifo`（L230-L245）：按 `listConsumable` 顺序扣减，lot 被并发改动或余额不足抛 IllegalStateException 触发整体回滚。
- `postTokenTxn`（L247-L258）：借贷不等直接抛异常，credit 为 0 时不写贷方分录。

## 依赖与契约

依赖 `AccountMapper`（wlt_accounts 条件更新）、`CreditLotMapper`（wlt_credit_lots）、`PayLedgerMapper`、`TokenLedgerMapper`（lastInsertId 取交易头 id）；异常类型由 `WalletExceptions` 提供。调用方契约：`chargeAvailable` 被 QuotaService 软预付结算调用（返回实扣数供 overage 补扣计算），`refundCreditsFromLot` 被 RefundService 的部分退款 claw 调用（credits 参数由调用方按 ceil 计算并自行处理失败路径）。`CreditLotMapper.markRefunded` 已不再被本服务调用（整批退款语义被部分退款取代）。核心不变量：token 流水借贷平衡（L249-L251），账户更新全部为带余额条件的 UPDATE。

## 风险与边界

- `chargeAvailable` 只扣到可用余额为止、返回实扣数：调用方若忽略返回值，overage 部分将静默丢失（QuotaService 负责补扣与 unbilled 记录）。
- `refundCreditsFromLot` 先记 REFUND 流水再扣账户/lot，三步原子但依赖事务回滚；账户可用余额不足时抛 `RefundInsufficientAvailableException`，claw 失败的兜底（跳过+审计）由 RefundService 决定。
- `settleReservation` 中 lot 扣减必须覆盖 actual（L240-L244），若历史 lot 与账户余额不一致会整单回滚，导致结算反复失败。
- `postPaymentSuccess` 的 `orderNo` 参数未参与记账（L66-L73），仅作为调用方上下文，未见使用。
