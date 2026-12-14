# platform/foundation-app-core/src/test/java/com/btxt/foundation/core/PurchaseFlowIT.java

- sha256: 7dc0fd8c0ab7d807d95cb2426e946e3234ba3f3ed440ceea0af3b2040665f201
- category: test
- loc: 194
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

覆盖"下单 → 支付 → 履约发额度 → 退款"的购买闭环，重点验证幂等键复用在订单/支付/退款三处的行为、他人订单不可见、订单超时关闭，以及双向账本不平衡度为 0。

## 关键实现

- 建单与幂等（L84-L95）：alice 注册并建 1000 额度商品；`postJson` 带 `Idempotency-Key: o-1` 建单返回 `PENDING_PAYMENT`；同 key 重复提交返回同一 order id。
- 越权负控制：bob 查 alice 的订单得 404（L97-L98）。
- 支付幂等（L100-L104）：同 key 支付 → `SUCCEEDED`，重复支付返回相同 `paymentNo`。
- 履约（L106-L112）：`awaitFulfilled` 轮询驱动 `fulfillment.runOnce()` 直到状态 `FULFILLED`（L145-L158，最多 50 次 ×100ms，超时抛 `AssertionError`）；钱包 `availableCredits=1000`、`lots[0].status=ACTIVE`；`payLedger.imbalance()` 与 `tokenLedger.imbalance()` 均为 0。
- 退款（L114-L130）：`r-1` 退款 `SUCCEEDED` 且重复退款返回同一 `refundNo`；钱包归 0、lot 变 `REFUNDED`、订单 `REFUNDED`；两账本不平衡度仍为 0；审计计数 `ORDER_PAY` 与 `ORDER_REFUND` 均 ≥1。
- 再退款被拒：换 key `r-2` 得 409（L132-L133）。
- 超时关闭（L135-L142）：新订单后 `closeExpired(0,100)` 返回 ≥1，订单状态 `CLOSED`，对该单支付得 409；断言新订单 id 与首单不同。

## 依赖与契约

`@SpringBootTest` + `@AutoConfigureMockMvc` + `@Testcontainers`（L35-L37），`MySQLContainer("mysql:8.4.13")`（L51）；`@DynamicPropertySource` 注入 datasource 三键与 `btxt.uploads.dir`（L53-L59）。依赖 bean：`ProductService`、`FulfillmentService`、`OrderService`、`PayLedgerMapper`、`TokenLedgerMapper`、`AuditMapper`。幂等语义按 `Idempotency-Key` 头承载，创建类接口统一期望 201。

## 风险与边界

- `awaitFulfilled` 是"轮询 + 手动推进 outbox"的混合等待，依赖 `runOnce()` 可重复调用；真实调度路径未验证。
- `closeExpired(0, 100)` 依赖以参数 0 表示"立即全部超时"的实现假设，属对方法语义的隐式耦合。
- 每轮 `Thread.sleep(100)` 共至多 5 秒，慢机上有超时抖动风险。
- 未覆盖部分支付失败、退款窗口（`btxt.payment.refund-window-hours`）超期被拒的路径。
