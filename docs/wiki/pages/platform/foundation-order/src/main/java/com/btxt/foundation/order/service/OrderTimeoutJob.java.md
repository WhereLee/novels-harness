# platform/foundation-order/src/main/java/com/btxt/foundation/order/service/OrderTimeoutJob.java

- sha256: 5cf15465e00e4935c891ff58de7119ec07b2bf003fd20e3922042d84e42d9295
- category: code
- loc: 34
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

订单超时轮询任务：按固定延迟周期调用订单服务，把超过配置分钟数仍未支付的订单批量关闭，并记录关闭数量。

## 关键实现

- 声明（L9-L15）：`@Component`，持有 `OrderService` 与 `timeoutMinutes`。
- 配置键（L17-L21）：`btxt.order.timeout-minutes`（默认 15）。
- 调度（L23）：`@Scheduled(fixedDelayString = "${btxt.order.timeout-poll-ms:60000}")`，毫秒字符串，默认 60 秒。
- 执行（L26）：`orders.closeExpired(timeoutMinutes, 100)`，批量上限 100 硬编码。
- 日志（L27-L29）：仅当关闭数大于 0 时输出 INFO 计数，为 0 时不输出。
- 容错（L30-L32）：捕获 `RuntimeException`，只打 `warn`，不让异常冒泡影响调度线程。

## 依赖与契约

依赖 `OrderService.closeExpired(int timeoutMinutes, int limit)`（`OrderService` L126 定义，内部使用注入的 `Clock` 计算截止时间与本模块 `OrderMapper` 状态更新）。需要主应用启用 `@EnableScheduling`（`CommerceCoreApplication` L8）。线程池、并发度与多实例互斥不由本文件配置或声明。

## 风险与边界

- 批次上限 100 写死在代码里，待关闭订单积压时需多轮才能清空，无自适应扩容。
- 异常被完全吞掉仅留 warn，长时间失败不会触发告警升级，也不会阻断后续轮次。
- 无分布式锁或租约：多实例部署时并发扫描，依赖 `OrderMapper` 的条件更新（乐观并发）避免重复处理，本文件不体现。
- `fixedDelay` 按字符串解析毫秒，配置写成 `60s` 会在启动期报错。
