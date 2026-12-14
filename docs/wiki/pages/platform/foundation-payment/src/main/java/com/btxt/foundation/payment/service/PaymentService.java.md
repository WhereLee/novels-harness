# platform/foundation-payment/src/main/java/com/btxt/foundation/payment/service/PaymentService.java

- sha256: deb728a420278ee7486710443ea60dec6e1df255012163361a4a88eaf6111e12
- category: code
- loc: 86
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

支付服务（Mock 渠道）：按幂等键创建支付单并立即置为成功（外部单号 MOCK-），随后把订单从 PENDING_PAYMENT 迁到 PAID、记支付清算流水、写 `order.paid` outbox 事件与审计记录；订单已被他单支付时翻译为支付冲突。

## 关键实现

- 幂等与归属（L40-L49）：`requireKey`（≤64，L80-L85）；`payments.findByUserAndKey` 命中直接返回；`orders.getOwned` 校验归属；订单必须 PENDING_PAYMENT。
- 插入支付单（L51-L60）：`PAY-`+UUID，status INITIATED（Mapper 固定）；`DuplicateKeyException` 竞态回查返回既有单（L54-L58）。
- 立即成功（L62-L65）：生成 `MOCK-` 外部单号，`markSucceeded` 影响 0 行抛「支付单状态异常」。
- 订单迁移（L66-L70）：`orders.markPaid` 抛状态冲突时改为 `PaymentConflictException("订单已被其他支付单支付")`。
- 后续动作（L71-L76）：`wallet.postPaymentSuccess(paymentNo, ...)` 幂等键 `pay:paymentNo`；`outbox.append("order", orderId, "order.paid", ...)`；`AuditService.append("ORDER_PAY")`。
- 终态重查（L77）：返回库中该幂等键对应支付单。

## 依赖与契约

依赖 `PaymentMapper`（pay_payments）、`OrderService.getOwned/markPaid`、`WalletService.postPaymentSuccess`、`OutboxWriter.append`、`AuditService`、`Clock`。事件契约：`order.paid` 由 `FulfillmentService` 消费发放 credits。全部步骤处于同一 `@Transactional`（L39）。

## 风险与边界

- 无真实支付网关交互，支付恒成功（L62-L65），仅适用于演示/测试渠道。
- 订单状态冲突被折叠为「已被其他支付单支付」（L69），语义只在该假设下成立。
- 事务内含 outbox 写入，事件与记账原子性由同一事务保证；下游消费必须容忍重复投递。
