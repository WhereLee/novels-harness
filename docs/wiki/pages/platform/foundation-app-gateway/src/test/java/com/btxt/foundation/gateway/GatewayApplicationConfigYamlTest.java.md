# platform/foundation-app-gateway/src/test/java/com/btxt/foundation/gateway/GatewayApplicationConfigYamlTest.java

- sha256: b7f9828f59dd8579484895acba6d274be6cd5b32ccd24a5e0a205a3df96e15ee
- category: test
- loc: 58
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

网关侧配置守卫：解析磁盘 `application.yml`/`application-prod.yml`，断言时区、优雅停机、dev CORS 默认值、readiness 只依赖 Redis，以及 prod 下密钥与 CORS 均无 dev 兜底。

## 关键实现

- `load(name)`（L14-L19）：`YamlPropertySourceLoader` 读 classpath 资源并断言列表非空，文件缺失即失败而非静默跳过。
- `baseYamlPinsTimezoneShutdownAndDevCorsDefault`（L21-L29）：`spring.jackson.time-zone=Asia/Shanghai`、`server.shutdown=graceful`、`spring.lifecycle.timeout-per-shutdown-phase=30s`，并要求 `btxt.gateway.cors.allowed-origins` 恰为 `${BTXT_GATEWAY_CORS_ALLOWED_ORIGINS:http://localhost:5173,http://127.0.0.1:5173}`（默认值即 Vite 开发源）。
- `readinessProbesGateOnRedisOnly`（L31-L47）：`probes.enabled=true`、liveness 仅 `livenessState`、readiness 为 `readinessState,redis`（注释标注 E02：网关无 DB、Kafka/Rabbit 不得进入）、`show-details` 必须为 null、Redis host/port 与两个 2s 超时固定。
- `prodYamlHasNoDevSecretOrCorsFallbacks`（L49-L57）：prod 的 `btxt.security.jwt-secret` 与 `btxt.gateway.context-secret` 为 `${BTXT_JWT_SECRET:}` / `${BOOKFRIEND_INTERNAL_AUTH_SECRET:}`，`cors.allowed-origins` 为 `${BTXT_GATEWAY_CORS_ALLOWED_ORIGINS:}`，三者均无默认值。

## 依赖与契约

纯 classpath 资源断言，不启上下文、不连 Redis。与核心模块同类测试形成对照：readiness include 名单只差 `db`（网关无数据库，此处仅 `readinessState,redis`）。被验证键：`spring.jackson.time-zone`、`server.shutdown`、`spring.lifecycle.timeout-per-shutdown-phase`、`management.endpoint.health.group.*.include`、`management.endpoint.health.show-details`、`spring.data.redis.host|port|connect-timeout|timeout`、`btxt.security.jwt-secret`、`btxt.gateway.context-secret`、`btxt.gateway.cors.allowed-origins`。

## 风险与边界

- 只断言 YAML 文本值，不验证环境变量解析后的运行时值；占位写法微调即导致失败。
- `show-details` 用 `isNull()`，将来显式写 `never` 会被判失败（过严）。
- 未断言 CORS 在 prod 下的拒绝逻辑（由 `GatewayCorsConfigTest` 覆盖），两类测试需同时通过才有意义。
- 未覆盖 profile 覆盖顺序（如 `application-local.yml` 是否改写 CORS 默认）。
