# platform/foundation-wallet/src/main/java/com/btxt/foundation/wallet/service/WalletService.java

- sha256: 23eccab23d4e72e7ecf4c76ee0fc41a64f7aeb1e2062fc3ce2578963cb5bce0f
- category: code
- loc: 237
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

钱包复式记账服务：维护用户可用/冻结 credits 账户、credit lot（权益批次）与 token/pay 两套流水；提供支付入账、退款出账、订单发放/回收、预留冻结/结算/释放与后付费扣费，全部操作按幂等键防重。

## 关键实现

- 科目常量（L19-L24）：`PAY_CLEARING`、`SALES_PAYABLE`、`PLATFORM_ISSUANCE`、`USER_CREDIT`、`USER_FROZEN`、`PLATFORM_REVENUE`。
- `ensureAccount`（L39-L51）：不存在则插入，`DuplicateKeyException` 并发创建时回读。
- `postPaymentSuccess`/`postPaymentRefund`（L61-L79）：以 `payLedger.countByKey` 幂等；`postPayTxn`（L81-L90）插交易头+一借一贷两条分录，金额 ≤0 抛异常。
- `issueOrderCredits`（L92-L105）：`lots.findByOrderId` 已存在返回 false（订单维度幂等）；插 lot 后记 `ISSUE` 流水（PLATFORM_ISSUANCE→USER_CREDIT）并 `addAvailable`。
- `refundOrderCredits`（L107-L131）：lot 已 REFUNDED 返回 true；有消费则拒绝；剩余额回冲需可用余额充足，流水 `REFUND` 后 `subtractAvailable`、`markRefunded`。
- `freezeForReservation`（L133-L146）：幂等键 `freeze:reservationNo`；条件更新 `freeze` 失败抛额度不足。
- `settleReservation`（L148-L177）：幂等键 `settle:`；actual 必须在 [0,reserved]（L154-L156）；先 `consumeFrozen`、再 `consumeLotsFifo`、再归还差额，终态流水分录 D=USER_FROZEN reserved / C=PLATFORM_REVENUE actual / C=USER_CREDIT released。
- `releaseReservation`（L179-L189）与 `postpaidCharge`（L191-L206）：后者可用余额不足返回 false，不动账。
- `consumeLotsFifo`（L208-L223）：按 `listConsumable` 顺序扣减，lot 被并发改动或余额不足抛 IllegalStateException 触发整体回滚。
- `postTokenTxn`（L225-L236）：借贷不等直接抛异常，credit 为 0 时不写贷方分录。

## 依赖与契约

依赖 `AccountMapper`（wlt_accounts 条件更新）、`CreditLotMapper`（wlt_credit_lots）、`PayLedgerMapper`、`TokenLedgerMapper`（lastInsertId 取交易头 id）；异常类型由 `WalletExceptions` 提供。核心不变量：token 流水借贷平衡（L227-L229），账户更新全部为带余额条件的 UPDATE。

## 风险与边界

- `postPayTxn` 先插交易头与分录、最后才校验金额为正（L87-L89），依赖事务回滚兜底。
- `settleReservation` 中 lot 扣减必须覆盖 actual（L220-L222），若历史 lot 与账户余额不一致会整单回滚，导致结算反复失败。
- `postPaymentSuccess` 的 `orderNo` 参数未参与记账（L62-L69），仅作为调用方上下文，未见使用。
