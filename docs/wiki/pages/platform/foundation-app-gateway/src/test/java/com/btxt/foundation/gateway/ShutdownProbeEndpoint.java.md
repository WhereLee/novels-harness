# platform/foundation-app-gateway/src/test/java/com/btxt/foundation/gateway/ShutdownProbeEndpoint.java

- sha256: 635fbead024871187e2a14982f47b6742b48e5272996faf749269a4f8f93b01b
- category: test
- loc: 33
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

网关侧测试专用探针端点（非测试用例）：提供固定睡眠 5 秒的 `GET /probe/slow`，用于 G0-G 验证网关进程收到 SIGTERM 时 `server.shutdown=graceful` 会等待在途请求完成。仅存在于测试类路径，且只有激活 `shutdown-probe` profile 时被组件扫描装配（L11-L17 注释）。

## 关键实现

- 装配控制：`@RestController` + `@Profile("shutdown-probe")`（L18-L19）；注释明确禁止复制到 `src/main` 或 prod profile，生产探针应改用 actuator（L15-L16）。
- `SLEEP_MILLIS = 5000L`（L22）：包级常量，作为在途时长口径。
- `slow()`（L26-L32）：`log.info` 记录开始（含毫秒数）→ `TimeUnit.MILLISECONDS.sleep(SLEEP_MILLIS)` → 记录"responding 200"→ 返回 `Map.of("status","probe-ok")`，由 Spring 序列化为 JSON 200。
- 与 core 侧同名类逐行同构，仅类注释中的工单号（G0-G 对 G0-H）与"网关侧"表述不同（L12-L14）。

## 依赖与契约

依赖 Spring MVC 注解与 SLF4J；需与同包 `ShutdownProbeSecurityConfig` 配合：后者以 `@Order(1)` 的独立 `SecurityFilterChain` 仅对 `/probe/**` permitAll，否则主 `GatewaySecurityConfig.gatewayChain` 会对未知路径要求 JWT 而返回 401。被外部脚本以真实 TCP 请求驱动，再向 JVM 发 SIGTERM 观察是否等待约 5 秒后仍回 200。

## 风险与边界

- 与 core 侧重复实现，改动（路径、时长、返回体）需两处同步，否则两侧停机脚本口径不一致。
- 5 秒固定睡眠使验证必然耗时数秒，且不可配置。
- profile 误激活即在生产暴露无鉴权慢端点，机制上没有额外保护。
- 方法声明 `throws InterruptedException`，被中断时以 500 呈现，无法区分停机中断与真实异常。
