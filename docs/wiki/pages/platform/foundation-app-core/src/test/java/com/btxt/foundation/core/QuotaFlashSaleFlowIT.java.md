# platform/foundation-app-core/src/test/java/com/btxt/foundation/core/QuotaFlashSaleFlowIT.java

- sha256: df655b3cdc36f50c16719e61ae4400020b36b09f33414073a61670aeca0f8670
- category: test
- loc: 260
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

以 MockMvc + 真实 MySQL 8.4 容器验证额度（reserve/settle/release/expire）与秒杀（限购、售罄、幂等、回滚释放）两条业务链，并额外用 200 线程并发压测证明不超卖。

## 关键实现

- `quotaAndFlashSaleLifecycle`（L108-L191）：注册 alice/bob/carol，`issueOrderCredits(aliceId,9001,1000)` 后 `reserve` 500 → 状态 RESERVED、同三元组重复预约返回相同 `reservationNo`（幂等，L122-L123）、账户 500 可用/500 冻结；`settle` 用 2000+1000 token 得 `actualCredits=4`、余额 996、冻结清零；重复 settle 返回 `charged()=true` 但余额不变（L134-L136）；release 后退款未扣、迟到 settle `charged()=false` 且 `unbilledCredits=1`（L142-L145）；`expireExpired(now+31min)` 计数为 1 且状态 EXPIRED（L147-L151）。
- 负控制：bob 无余额时 `reserve` 抛 `WalletExceptions.InsufficientCreditsException`（L153-L154）。
- 秒杀链路（L156-L190）：建商品与活动（5000 分、库存 3、限购 1）；首次下单 201 且 `amountCents=50`；同 `Idempotency-Key` 重复下单返回同一订单 id（L164-L165）；第 4 单 429 `LIMIT_REACHED`；bob/carol 各一单后 dave 得 429 `SOLD_OUT` 且 `sold=3`；随后 `closeExpired(0,100)` + `releaseService.runOnce()` 把 `sold` 归零并允许 alice 复购（L182-L189），末态 `tokenLedger.imbalance()==0`。
- `flashSaleNoOversellUnderConcurrency`（L193-L232）：直接 `users.insert` 造 200 个用户（L199-L204），32 线程池 + `ready/start` 双 CountDownLatch 同时放行（L205-L228），把 `SoldOutException`/`LimitReachedException` 记为预期失败，其它异常收集到 `unexpected`；断言成功数恰为 5、`sold=5`、`unexpected` 为空（L229-L231）。
- 辅助：`usage`（L234-L237）构造 `UsageCommand`；`purchase`（L239-L245）断言 201 并取体；`register`（L247-L255）取 `$.accessToken`。

## 依赖与契约

`@SpringBootTest` + `@AutoConfigureMockMvc` + `@Testcontainers`（L52-L54），`MySQLContainer("mysql:8.4.13")`（L68）；`@DynamicPropertySource`（L70-L76）注入 datasource 三键与 `btxt.uploads.dir`（指向 `Files.createTempDirectory` 的临时目录，L57-L65）。依赖镜像可拉取与 Docker 可用；依赖 `Clock` bean 供 `LocalDateTime.now(clock)`。

## 风险与边界

- 两个测试方法共享同一容器与同一 Flyway 初始化的库，用户名（alice/bob/carol、cuser*）不与其它 IT 冲突，但同一类内顺序执行互不影响的前提是用户名唯一。
- 并发回归 32 线程/200 用户，若连接池 < 32 会退化为串行，超卖断言可能因竞争不足而失去证明力。
- `closeExpired(0,100)` 依赖订单超时分钟参数恰好为 0 的语义，属对实现签名的直接假设。
- 秒杀发布/回滚的异步性用 `releaseService.runOnce()` 手动驱动，未验证调度器自动触发路径。
