# platform/foundation-app-gateway/src/test/java/com/btxt/foundation/gateway/ShutdownProbeSecurityConfig.java

- sha256: d9803119d1041676a34169a6a0d6dfc2ff7e4e1f406186ab739c57d1338d6029
- category: test
- loc: 30
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

网关侧停机验证探针的独立安全放行配置（非测试用例）：仅测试类路径 + `shutdown-probe` profile 生效，用更高优先级的安全链只放行 `/probe/**`，其余请求继续走主链（L11-L17 注释）。

## 关键实现

- 装配控制：`@Configuration` + `@Profile("shutdown-probe")`（L18-L19）；profile 未激活时该 bean 不存在，零生产影响。
- `shutdownProbeChain(HttpSecurity)`（L22-L29）：`securityMatcher("/probe/**")` → `csrf(AbstractHttpConfigurer::disable)` → `authorizeHttpRequests(anyRequest().permitAll())` → `http.build()`。
- `@Order(1)`（L23）：优先于主 `GatewaySecurityConfig.gatewayChain`，使 `/probe/**` 在匹配本链后不再进入要求 JWT 的主链（注释 L14-L16）。
- 与 core 侧同名类逐行同构，差异仅在 javadoc 引用的主链方法名（`GatewaySecurityConfig#gatewayChain`，L14）与工单号 G0-G。

## 依赖与契约

依赖 Spring Security 多链匹配语义：安全链按 `@Order` 排序，第一个 `securityMatcher` 命中者负责该请求。与同包 `ShutdownProbeEndpoint`（`GET /probe/slow`，同为 `shutdown-probe` profile）成对使用；外部契约是"该 profile 下 `/probe/**` 免鉴权、路径必须位于 `/probe/` 前缀"。

## 风险与边界

- 依赖 `@Order(1)` 的唯一性；若主链或其他链也调低 order，匹配先后将不确定。
- `/probe/**` 为通配放行，测试类路径后续新增探针端点会自动免鉴权。
- 注释声明"不引入任何生产行为变更"，但机制上仅靠 profile 隔离，未在代码中断言环境非 prod。
- `@Order(1)` 与核心侧同名类取值相同，同一 JVM 若同时装配两个模块的探针配置会产生两条同序链。
