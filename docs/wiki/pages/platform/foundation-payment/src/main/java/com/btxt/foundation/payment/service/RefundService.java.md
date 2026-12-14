# platform/foundation-payment/src/main/java/com/btxt/foundation/payment/service/RefundService.java

- sha256: 2a410699fb3ab97097d8305e950d865dcb2d63678e1bdab4be5c739c2813f90e
- category: code
- loc: 126
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

退款服务（V2-D09 部分退款语义）：校验订单状态与退款窗口、锁支付行后按 `min(未退款金额, credits 折算上限)` 允许任意金额的部分退款；写退款单、回退清算流水，已履约订单按进位 claw 回 credits（部分扣减 lot 的 refunded_credits），只有退清最后一分钱才把订单置 REFUNDED；全程幂等键防重并写审计。

## 关键实现

- 构造（L32-L45）：注入 `btxt.payment.refund-window-hours`（默认 168）并校验 `windowHours >= 1`（L35-L37），非法配置启动即失败。
- 幂等与归属（L50-L54）：`requireKey` 校验幂等键（≤64，L112-L117）；`refunds.findByUserAndKey` 命中直接返回；`orders.getOwned` 做归属校验。
- 状态与窗口（L56-L62）：仅 PAID/FULFILLED 可退；`paidAt` 必须存在且不早于 `now - windowHours`，否则抛"已超过退款窗口"（L60-L62）。
- 退款上限计算（L63-L89）：`payments.findSucceededByOrder` 定位成功支付单；`payments.lockById`（FOR UPDATE）锁支付行（L69，B2 注释：串行化同支付并发退款，`sumSucceededByPayment` 只读已提交行，不加锁时不同 Idempotency-Key 并发会双重计算 maxMoneyRefund 造成超退）；已履约时 `totalCreditsIssued = tokenAmount × quantity`（L72-L75）；`refundableCredits = lot.remaining()`（未消耗且未退，L76-L77）；`maxMoneyRefund = 支付额 - sumSucceededByPayment`（L78）；`creditBound = refundableCredits × 订单额 / totalCreditsIssued`（L79-L81）；`allowedMax = min(两者)`（L82）；`amountCents=null` 表示退全部允许额（L83）；`amount<=0` 与 `> allowedMax` 分别拒绝（L84-L89）。
- claw 计算（L90-L94）：B1 注释——claw 用进位 `(amount × totalCreditsIssued + 订单额 - 1) / 订单额`，保证每次退款收回 credits 价值 ≥ 退款金额，且 `amount ≤ creditBound` 时可证 `claw ≤ refundableCredits`（不会超过 lot 余量）。
- 退款执行（L95-L109）：插 `REF-` 退款单（reason 截 500，L119-L124）；`wallet.postPaymentRefund` 记反向清算分录（幂等键 `refund:<refundNo>`）；已履约且 claw>0 时 `wallet.refundCreditsFromLot` 部分扣减 lot（L99-L101，claw 失败抛 `RefundLotUsedException`/`RefundInsufficientAvailableException` 整单回滚）；**只有 `amount == maxMoneyRefund`（退清）才 `orders.markRefunded`**（L102-L104）；`markSucceeded` 置 SUCCEEDED；审计带 `claw_credits` 字段（L106-L108）；返回值重查 `findByUserAndKey`（L109）。

## 依赖与契约

依赖 `RefundMapper`（insert/findByUserAndKey/sumSucceededByPayment/markSucceeded）、`PaymentMapper`（findSucceededByOrder/lockById）、`OrderService`（getOwned/item/markRefunded）、`WalletService`（postPaymentRefund/refundCreditsFromLot/lotByOrder）、`AuditService`、`Clock`。异常 `RefundNotAllowedException` 统一映射 409 `STATE_CONFLICT`（见 ApiExceptionHandler）。与 `FulfillmentService` 的认领窗口契约：部分退款未退清时订单仍是 PAID，但 `sumSucceededByOrder > 0` 会让履约 skip（REFUND_STARTED），不会先退钱再发全量 credits。

## 风险与边界

- 锁序：`payments.lockById`（pay_payments 行锁）→ `wallet.refundCreditsFromLot`（wlt_credit_lots 行锁）→ `orders.markRefunded`（orders 行锁）；支付路径若在其他事务中先锁 orders 再锁 pay_payments，存在理论上死锁窗口（当前仓库未发现反向锁序调用方）。
- claw 进位意味着多次部分退款累计收回的 credits 可能略多于按比例值（每次向上取整），但每次都受 `amount ≤ creditBound` 约束、单次不超 lot 余量；多次退款合计可退金额受 `maxMoneyRefund` 收敛。
- `creditBound` 在 `order.amountCents() == 0` 时退化为 `maxMoneyRefund`（L79-L81 三元条件），零元单语义无 credits 折算。
- `refunds.markFailed` 无调用方；退款单一旦插入即在本事务内走 SUCCEEDED，失败靠异常回滚，不落 FAILED 单。
