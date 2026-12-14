# platform/foundation-app-core/src/test/java/com/btxt/foundation/core/ShutdownProbeSecurityConfig.java

- sha256: 2b754c2b2dc8b4ad183f7292203a3a443efeca78e357b8af5195f726a8eb8e53
- category: test
- loc: 30
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

为 core 侧停机验证探针单独放行安全策略（非测试用例）：仅测试类路径 + `shutdown-probe` profile 生效，用一条更高优先级的独立安全链只放行 `/probe/**`，避免影响主链行为（L11-L17 注释）。

## 关键实现

- 装配控制：`@Configuration` + `@Profile("shutdown-probe")`（L18-L19），未激活该 profile 时完全不参与装配。
- `shutdownProbeChain(HttpSecurity)`（L22-L29）：`http.securityMatcher("/probe/**")` 限定作用域，`csrf(AbstractHttpConfigurer::disable)` 关闭 CSRF，`authorizeHttpRequests(auth -> auth.anyRequest().permitAll())` 全部放行，最后 `http.build()` 返回链。
- `@Order(1)`（L23）：保证该链排在主 `SecurityConfig.securityFilterChain` 之前，`/probe/**` 请求先匹配本链即终止匹配，不会落到主链的 JWT 要求上（注释 L14-L16 说明主链对未知路径要求 JWT）。
- 作用域收敛：`securityMatcher` 只匹配 `/probe/**`，其余请求仍走主链，因此本类不构成对生产安全策略的任何放宽。

## 依赖与契约

依赖 Spring Security 的 `SecurityFilterChain` bean 语义与主链同样以 bean 形式注册；与同包 `ShutdownProbeEndpoint`（`@Profile("shutdown-probe")` 的 `GET /probe/slow`）成对使用。外部契约是"探针路径 `/probe/**` 在 `shutdown-probe` profile 下无需认证"，此约定同时要求端点路径必须落在 `/probe/**` 前缀内。

## 风险与边界

- 两个 bean 都标注 `@Order(1)` 之外的排序依赖 bean 名/顺序，若将来新增同序安全链，匹配顺序不确定。
- 放行范围是通配 `/probe/**`，若在测试类路径新增其它探针端点，会被一并免鉴权。
- 关闭 CSRF 仅在本 profile 生效，已在注释中声明不影响生产，但机制上依赖 profile 不被误激活。
- 未发现对 `shutdown-probe` 之外的 profile 组合（如同时激活 `prod`）做显式限制，误组合时本链仍会放行。
