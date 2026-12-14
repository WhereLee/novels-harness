# platform/foundation-app-core/src/test/resources/application.properties

- sha256: ff9b2c3b3bf9f7e78a837b7354362e897c1ca006de3bdba7482728fc8230564e
- category: test
- loc: 4
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

core 模块的测试作用域配置片段（4 行键值）：把四个后台轮询属性统一抬高到 3600000 毫秒（1 小时），使 `@SpringBootTest` 期间定时任务实际处于"长时间空转"状态，避免轮询线程在断言进行中改写订单/额度/秒杀/发件箱状态。

## 关键实现

- `btxt.outbox.poll-ms=3600000`（L1）：对应 `FlashSaleReleaseService`（`@Scheduled(fixedDelayString = "${btxt.outbox.poll-ms:2000}")`）与 `FulfillmentService`（同键同默认）的调度周期；主配置 `application.yml` 中该键为 2000（`platform/foundation-app-core/src/main/resources/application.yml` L70）。
- `btxt.order.timeout-poll-ms=3600000`（L2）：对应 `OrderTimeoutJob`（`${btxt.order.timeout-poll-ms:60000}`）；主配置为 60000（同 yml L66）。
- `btxt.quota.expiry-poll-ms=3600000`（L3）：对应 `QuotaService`（`${btxt.quota.expiry-poll-ms:60000}`）；主配置为 60000（同 yml L74）。
- `btxt.flashsale.poll-ms=3600000`（L4）：对应 `FlashSaleStatusJob`（`${btxt.flashsale.poll-ms:30000}`）；主配置为 30000（同 yml L76）。
- 四个值完全一致（均为 1 小时），体现"统一拉长、而非逐项精调"的取向；文件不含注释、不含其它键。

## 依赖与契约

位于 `src/test/resources` 根部，随测试类路径生效；主模块同名键定义在 `application.yml`，两者的合并结果由 Spring Boot 属性源顺序决定，本文件本身不体现该顺序。被验证方为上述四个 `@Scheduled(fixedDelayString=...)` 消费点：属性名拼错会静默回落到代码内默认值，测试不会报错，只会恢复高频轮询。

## 风险与边界

- 属性键名与 `@Scheduled` 中的占位符必须逐字一致，否则静默失效（Spring 的占位符默认值机制不报错）。
- 与 IT 用例（如 `PurchaseFlowIT`、`QuotaFlashSaleFlowIT`）显式调用 `runOnce`/`closeExpired` 的手动驱动方式互为补充：若某用例依赖自动调度，本文件会把其等待窗口拉长到 1 小时，表现为超时而非明确失败。
- 3600000 只是"足够长"，不保证在被中断前绝不触发（首次触发时机由 `fixedDelayString` 语义决定），存在长跑测试中意外触发的理论可能。
- 未覆盖 `btxt.recon.cron` 等其它调度键，对账任务在本模块测试中仍按 cron 默认值参与调度。
