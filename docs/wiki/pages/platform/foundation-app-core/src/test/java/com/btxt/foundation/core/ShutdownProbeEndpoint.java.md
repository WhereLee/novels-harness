# platform/foundation-app-core/src/test/java/com/btxt/foundation/core/ShutdownProbeEndpoint.java

- sha256: ce5f9e1237166537fdae0f5650fa1fe1c479c83c025d10bb6762fb6e0c00458c
- category: test
- loc: 34
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

测试专用探针端点（非测试用例）：暴露一个固定睡眠 5 秒的 `GET /probe/slow`，供 G0-H 验证 core 进程收到 SIGTERM 时 `server.shutdown=graceful` 会等待在途请求完成。仅存在于测试类路径，且只在激活 `shutdown-probe` profile 时被组件扫描装配（L11-L18 注释）。

## 关键实现

- 装配控制：`@RestController` + `@Profile("shutdown-probe")`（L19-L20）；类注释明确禁止复制到 `src/main` 或 prod profile，生产探针应改用 actuator（L15-L16）。
- `SLEEP_MILLIS = 5000L`（L23）：包级可见常量，作为"在途时长"的唯一口径，便于外部脚本估算等待窗口。
- `slow()`（L27-L33）：先 `log.info` 打出开始日志（含睡眠毫秒数），`TimeUnit.MILLISECONDS.sleep(SLEEP_MILLIS)`，结束后再打一条"responding 200"日志，返回 `Map.of("status","probe-ok")`（Spring 序列化为 JSON）。
- 睡眠期间线程阻塞在业务方法内，不占用额外线程池，从而让容器关停流程必须等待该请求完成——这正是优雅停机验证所需的"在途请求"。

## 依赖与契约

依赖 Spring MVC 注解与 SLF4J；作为测试源码与 `ShutdownProbeSecurityConfig`（同包，`@Order(1)` 只放行 `/probe/**`）成对使用，否则主安全链会对未知路径要求 JWT 而返回 401。被外部验证脚本以真实 TCP 请求驱动，并配合向 JVM 发送 SIGTERM 观察是否在 ~5 秒后仍返回 200。

## 风险与边界

- 与网关同名类完全同构（两侧各一份），修改睡眠时长或路径需同步两处，否则 SIGTERM 脚本口径不一致。
- 固定 5 秒睡眠使该验证必然耗时数秒，且未做可配置化。
- 若 `shutdown-probe` profile 在生产被误激活，会暴露一个可被任意调用的慢端点（注释已明确禁止，但机制上无强制）。
- `InterruptedException` 直接外抛（方法声明 `throws`），被打断时表现为 500，不区分停机中断与真实故障。
