# platform/foundation-payment/src/main/java/com/btxt/foundation/payment/service/RefundService.java

- sha256: caa5d7929012f1f59cfee9560aedcb760c784e629086bb117f34125d652f341f
- category: code
- loc: 95
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

退款服务：校验订单状态与退款窗口、定位成功支付单，写退款单后回退支付清算流水，若订单已履约则回收未消费 credits，最后标记退款成功并写审计；按用户+幂等键与支付单唯一性双重防重。

## 关键实现

- 幂等与归属（L44-L49）：`requireKey` 校验幂等键（≤64，L82-L87）；`refunds.findByUserAndKey` 命中直接返回；`orders.getOwned` 做归属校验。
- 状态与窗口（L50-L56）：仅 PAID/FULFILLED 可退；`paidAt` 必须存在且不早于 `now - windowHours`（配置 `btxt.payment.refund-window-hours` 默认 168，L32）。
- 支付单定位（L57-L64）：必须存在 SUCCEEDED 支付单；`findByPayment` 已存在退款单则直接返回该单（同一支付单只退一次）。
- 退款执行（L65-L79）：`wasFulfilled` 记录原状态；插入 `REF-` 退款单（REASON 截 500，L89-L94）；`orders.markRefunded` 状态 CAS；`wallet.postPaymentRefund` 记反向清算分录；已履约需 `wallet.refundOrderCredits`（lot 全部未消费才允许）；`markSucceeded`；`AuditService.append("ORDER_REFUND")`。
- 返回值重查 `findByUserAndKey`（L79），保证与库中终态一致。

## 依赖与契约

依赖 `RefundMapper`、`PaymentMapper.findSucceededByOrder`、`OrderService.getOwned/markRefunded`、`WalletService.postPaymentRefund/refundOrderCredits`、`AuditService`、`Clock`。异常 `RefundNotAllowedException` 统一映射 409 `STATE_CONFLICT`（见 ApiExceptionHandler L107-L113）。

## 风险与边界

- 全额退款：金额固定 `order.amountCents()`（L67），无部分退款路径。
- 履约后退款在 lot 已部分消费时抛 `RefundLotUsedException`，整笔退款回滚（L116-L118 见 WalletService）。
- 退款窗口以 `paidAt` 计算，`windowHours<=0` 时所有退款均被拒；未见参数下限校验。
