# platform/foundation-app-core/src/test/java/com/btxt/foundation/core/QuotaFlashSaleFlowIT.java

- sha256: f9b352c400b31ce5a065b81900247da31628276afd11fc5be6014edbb4933228
- category: test
- loc: 259
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

以 MockMvc + 真实 MySQL 8.4 容器验证额度（reserve/settle/release/expire）与秒杀（限购、售罄、幂等、回滚释放）两条业务链，并额外用 200 线程并发压测证明不超卖。V2-D09 起迟到结算语义改为软预付补扣（`charged=true`），本类承载该行为的回归断言。

## 关键实现

- `quotaAndFlashSaleLifecycle`（L107-L190）：注册 alice/bob/carol，`issueOrderCredits(aliceId,9001,1000)` 后 `reserve` 500 → 状态 RESERVED、同三元组重复预约返回相同 `reservationNo`（幂等，L121-L122）、账户 500 可用/500 冻结；`settle` 用 2000+1000 token 得 `actualCredits=4`、余额 996、冻结清零；重复 settle 返回 `charged()=true` 但余额不变（幂等，L133-L135）。
- release 后迟到 settle（L141-L144）：`charged()=true`、`unbilledCredits=0`、可用从 996 扣到 995——软预付语义下迟到用量直接从可用余额补扣（`late:` 幂等键），余额不足才记 unbilled；居中负控制是 bob 无余额时 `reserve` 抛 `WalletExceptions.InsufficientCreditsException`（L152-L153）。
- `expireExpired(now+31min)` 计数为 1、状态 EXPIRED、可用保持 995、冻结归零（L146-L150）。
- 秒杀链路（L155-L189）：建商品与活动（5000 分、库存 3、限购 1）；首次下单 201 且 `amountCents=50`；同 `Idempotency-Key` 重复下单返回同一订单 id（L163-L164）；第 4 单 429 `LIMIT_REACHED`；bob/carol 各一单后 dave 得 429 `SOLD_OUT` 且 `sold=3`；随后 `closeExpired(0,100)` + `releaseService.runOnce()` 把 `sold` 归零并允许 alice 复购（L181-L188），末态 `tokenLedger.imbalance()==0`。
- `flashSaleNoOversellUnderConcurrency`（L192-L231）：直接 `users.insert` 造 200 个用户（L198-L203），32 线程池 + `ready/start` 双 CountDownLatch 同时放行（L204-L227），把 `SoldOutException`/`LimitReachedException` 记为预期失败，其它异常收集到 `unexpected`；断言成功数恰为 5、`sold=5`、`unexpected` 为空（L228-L230）。
- 辅助：`usage`（L233-L236）构造 `UsageCommand`，末两位 provider/model 传 null（走默认定价）；`purchase`（L238-L244）断言 201 并取体；`register`（L246-L254）取 `$.accessToken`。

## 依赖与契约

`@SpringBootTest` + `@AutoConfigureMockMvc` + `@Testcontainers`（L51-L54），`MySQLContainer("mysql:8.4.13")`（L66-L67）；`@DynamicPropertySource`（L69-L75）注入 datasource 三键与 `btxt.uploads.dir`（指向 `Files.createTempDirectory` 的临时目录，L56-L64）。依赖镜像可拉取与 Docker 可用；依赖 `Clock` bean 供 `LocalDateTime.now(clock)`。`UsageCommand` 13 参数形态（含末尾 provider/model）与 quota 模块签名绑定。

## 风险与边界

- 两个测试方法共享同一容器与同一 Flyway 初始化的库，用户名（alice/bob/carol、cuser*）不与其它 IT 冲突，但同一类内顺序执行互不影响的前提是用户名唯一。
- 并发回归 32 线程/200 用户，若连接池 < 32 会退化为串行，超卖断言可能因竞争不足而失去证明力。
- `closeExpired(0,100)` 依赖订单超时分钟参数恰好为 0 的语义，属对实现签名的直接假设。
- 秒杀发布/回滚的异步性用 `releaseService.runOnce()` 手动驱动，未验证调度器自动触发路径。
- 迟到结算的补扣金额依赖默认定价种子（1/2/2 每千 token），改种子会连带改断言数值。
