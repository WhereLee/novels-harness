# platform/foundation-app-core/src/test/java/com/btxt/foundation/core/RefundPricingFlowIT.java

- sha256: a6043c481f43a781c0f9f7793561a9d26f5bfc5bda3d68f35feadb3ca6823d8b
- category: test
- loc: 496
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

V2-D09 行为级负控制集成测试（Testcontainers MySQL 全栈）：软预付 overage 结算、按模型定价与未来规则排除、reserve-max 封顶、部分退款上限/claw 进位/退清才 REFUNDED、限购快照、并发退款不超退、以及非 PAID 订单的 `order.paid` 事件跳过+审计。

## 关键实现

- 环境装配（L55-L79）：`@SpringBootTest`+`@AutoConfigureMockMvc`+`@Testcontainers`，`MySQLContainer("mysql:8.4.13")`，`@DynamicPropertySource` 注入 datasource 三键与 `btxt.uploads.dir`；直接 `@Autowired` 领域服务与 Mapper（而非走 HTTP）驱动业务流，注册仍经 MockMvc（L486-L494）。
- overage 结算正例（L141-L167）：1000 credits、按 token 预留 5；settle 10000/1000 tokens 计价 12（default 规则 1/2/2），冻结 5 + 可用补扣 7、unbilled 0、可用余 988；同参重放幂等且不重复扣；`tokenLedger.imbalance()==0`。
- 余额耗尽负例（L169-L187）：仅 3 credits 时结算 60 credits 的用量——实收 3（2 冻结+1 补扣）、unbilled 57 落库并可从 `quota.get` 回读，两账本不平衡 0。
- 模型定价（L189-L208）：插 `mimo/t-mimo`（10/0/0/0，2026）与 `t-future`（50，2030）两行；命中模型按 10 计价（预留 10、结算 20）；未来规则因 `effective_from <= now` 被排除、回落 default（1/2/2）；未知模型同样回落 default。
- reserve 估算与封顶（L210-L226）：超大 token 估算被 clamp 到 `reserveMax=2000`；legacy `estimateCredits=100` 原样预留；无 token 无 estimate 回落 `reserveEstimate=500`。
- 部分退款上限（L228-L260）：tokenAmount 100 / 价 1000，先消费 30 → creditBound=700；退 800 被 409"超过可退上限"且无退款单落库；`amountCents=null` 退 700、lot remaining 0 且状态 REFUNDED（满额自动转移）、钱包归 0；再退被"无可退金额"拒、订单保持 FULFILLED。
- 未履约退全额（L262-L275）：PAID 未 FULFILLED 时退 1000 不 claw、无 lot、订单 REFUNDED。
- 退清才迁移状态（L277-L292）：先退 400 订单仍 PAID，再退 600（退清）才 REFUNDED，`sumSucceededByPayment==1000`。
- 迟到 paid 事件跳过（L294-L321）：退清后手工追加 `order.paid` 事件 → 履约 skip（REFUND_STARTED）且 `FULFILLMENT_SKIPPED` 审计 +1（V2-D09 条款 6-1）、事件被 markPublished 不重试、所有 lot 为 REFUNDED。
- 限购快照（L323-L345）：折扣 5000bp → 单价 50 且订单明细 `unitPriceCents==50`（实付单价）；首购后 `limit_snapshot==2`；把活动 `per_user_limit` 调到 5 后第三次购买仍被快照 2 拒绝。
- 非整除 claw（L361-L383，B1 反例）：3 credits / 1000 分——creditBound=⌊2·1000/3⌋=666，claw=⌈666·3/1000⌉=2（进位价值 666.67 分 ≥ 666），退 666 后 lot 归零、再退被拒。
- 并发不超退（L385-L427，B2 反例）：两个不同 Idempotency-Key 并发退 400，靠 `payments.lockById` 支付行锁串行化——至多一笔成功、第二笔被 allowedMax=333 拒绝，`sumSucceededByPayment ≤ 400`。
- 履约前部分退款（L429-L458，B3 反例）：PAID 未履约先退 400，迟到 paid 事件被 REFUNDED_STARTED 条件 skip（不发放、留审计、订单保持 PAID）。
- 辅助（L347-L359、L460-L484）：`countUsed`/`succeededPaymentId` 直查 JDBC；`insertRule`/`usage`/`uid` 构造测试数据。

## 依赖与契约

依赖 `WalletService`/`QuotaService`/`OrderService`/`PaymentService`/`RefundService`/`FulfillmentService.runOnce`/`FlashSaleService` 及各 Mapper、`AuditMapper.countByAction`、`MeterRegistry`、`OutboxMapper`/`OutboxWriter`；默认定价规则来自 V7 种子（default/default 1/2/2/0），模型规则经 `insertRule` 注入。断言契约：`SettleResult.actualCredits` 语义为"实收金额"（冻结+补扣），`unbilledCredits` 为未收差额；账本不变量以 `payLedger.imbalance()`/`tokenLedger.imbalance()` 双清零收尾。

## 风险与边界

- 并发用例（L385-L427）断言 `succeeded400 <= 1` 而非 ==1：若两笔都因调度/回滚失败也满足，属宽松下界断言，不锁定"恰好一笔成功"。
- 用 `jdbc.update` 直接改 `fs_activities.per_user_limit`（L340）绕过服务层，验证的是 mapper 快照口径而非活动管理接口。
- 未覆盖退款窗口超期（`refund-window-hours`）与退款审计明细断言；`register` 依赖固定口令 `Password123` 与注册开关默认开。
- `fulfillment.runOnce()` 手动驱动而非等待调度线程，与 PurchaseFlowIT 相同的测试性假设。
