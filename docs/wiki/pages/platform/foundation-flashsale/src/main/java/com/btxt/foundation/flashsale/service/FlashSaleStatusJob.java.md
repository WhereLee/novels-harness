# platform/foundation-flashsale/src/main/java/com/btxt/foundation/flashsale/service/FlashSaleStatusJob.java

- sha256: 36ce7e58039205b2e373481f992361db3802b5f0c1fd370a2565b00d14791ad0
- category: code
- loc: 28
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

抢购活动状态轮询任务：按固定延迟周期驱动两段状态迁移——把到开始时间的活动置为进行中（`activateDue`），把到结束时间的活动置为已结束（`endDue`）。

## 关键实现

- 声明（L8-L16）：`@Component`，构造注入 `FlashSaleService`。
- 调度（L19）：`@Scheduled(fixedDelayString = "${btxt.flashsale.poll-ms:30000}")`，默认 30 秒。
- 执行顺序（L22-L23）：先 `activateDue()` 再 `endDue()`，两次调用的返回值被丢弃。
- 容错（L24-L26）：两条调用置于同一 `try`，捕获 `RuntimeException` 后只输出 `warn`。

## 依赖与契约

依赖 `FlashSaleService.activateDue()`/`endDue()`（该服务内以注入 `Clock` 取 `LocalDateTime.now(clock)` 并调用 `ActivityMapper.activateDue/endDue`，返回更新行数）。需要主应用 `@EnableScheduling`（`CommerceCoreApplication` L8）。返回的活动更新数量在此被忽略，任务不暴露指标。

## 风险与边界

- 两条迁移共用一个 `try`：`activateDue` 抛异常会直接跳过本轮 `endDue`，活动结束顺延到下个周期。
- 返回值被丢弃且成功路径无日志，任务是否真正更新了活动在运行期不可观测。
- 无多实例互斥，重复扫描依赖 `ActivityMapper` 的带条件 UPDATE 幂等，本文件不体现。
- 异常被吞掉只留 warn，持续故障不会被上报为失败。
