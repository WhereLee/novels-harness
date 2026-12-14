# platform/foundation-app-core/src/test/java/com/btxt/foundation/core/ApplicationConfigYamlTest.java

- sha256: 8ced8ada262cbd1513a503faf051eff06fcc6b445a8a95959625250e22771cd2
- category: test
- loc: 91
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

契约 §12 配置守卫：直接解析磁盘上的 `application.yml` / `application-prod.yml` 断言时区、优雅停机、探针分组与 prod 无 dev 兜底；再用轻量 `ApplicationContextRunner` 证明关键属性确实能绑定到 Boot 的配置对象。

## 关键实现

- `load(name)`（L21-L26）：`YamlPropertySourceLoader` 从 classpath 读文件并断言非空，避免文件缺失时静默通过。
- `baseYamlPinsShanghaiTimezoneAndGracefulShutdown`（L28-L34）：`spring.jackson.time-zone=Asia/Shanghai`、`server.shutdown=graceful`、`spring.lifecycle.timeout-per-shutdown-phase=30s`。
- `prodYamlHasNoDevSecretFallbacks`（L36-L42）：prod 的 `btxt.security.jwt-secret` 与 `btxt.internal.secret` 必须是 `${BTXT_JWT_SECRET:}` / `${BOOKFRIEND_INTERNAL_AUTH_SECRET:}`，即占位无默认值。
- `readinessProbesGateOnMysqlAndRedisOnly`（L44-L60）：`probes.enabled=true`、liveness 仅 `livenessState`、readiness 为 `readinessState,db,redis`（注释标注 E02：Kafka/Rabbit 不得进入）、`show-details` 必须为 null（不外泄）、Redis host/port/两个超时（2s）固定写法。
- 绑定验证：`redisHostAndPortBindToLettuceConnectionFactory`（L62-L78）用 `DataRedisAutoConfiguration` 起最小上下文，断言 `DataRedisProperties` 与 `LettuceConnectionFactory` 的 host/port 同步；`jacksonTimeZonePropertyBinds`（L80-L90）断言 `JacksonProperties.getTimeZone().getID()`。

## 依赖与契约

不连数据库、不连 Redis，仅依赖 classpath 上的 `application.yml`/`application-prod.yml` 与 Boot 自动配置类（`DataRedisAutoConfiguration`、`JacksonAutoConfiguration`）。被验证的键：`spring.jackson.time-zone`、`server.shutdown`、`spring.lifecycle.timeout-per-shutdown-phase`、`management.endpoint.health.*`、`spring.data.redis.*`、`btxt.security.jwt-secret`、`btxt.internal.secret`。

## 风险与边界

- 断言的是 YAML 文本级值而非运行时生效值；`${VAR:}` 写法改动（例如改用空默认值）会使断言失败但与安全性无必然关系。
- `show-details` 用 `isNull()` 判定，若将来显式写 `never` 也会失败（断言过严）。
- 绑定用例使用自动配置最小上下文，未覆盖生产 profile 下的覆盖顺序（如环境变量优先）。
- 未验证 Kafka/Rabbit 健康指示器是否真的不在容器内，只验证了探针 include 名单字符串。
