# platform/foundation-app-core/src/main/resources/application.yml

- sha256: 06d6b3944c59f5cd2dd74a8903625e95217356c0cf9b10585bcc51b1ff3ef1d3
- category: config
- loc: 78
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

核心应用（commerce-core）的默认配置：应用名、时区、Redis 连接、端口、Actuator 探针分组、MyBatis 参数映射，以及 `btxt.*` 业务参数的全部默认值与 env 覆盖点。

## 关键实现

- 应用与时区（L1-L6）：`spring.application.name=commerce-core`；Jackson `time-zone: Asia/Shanghai`（L5-L6 注释说明 HMAC 时间窗依赖宿主 chrony）。
- 停机（L7-L8）：`timeout-per-shutdown-phase: 30s`，配合 `server.shutdown: graceful`（L24）。
- Redis（L9-L16）：`host=${REDIS_HOST:redis}`、`port=${REDIS_PORT:6379}`、`connect-timeout/timeout` 均为 2s（L15-L16 收紧以缩短 readiness 阻塞）。
- 上传（L17-L20）：multipart 单文件 80MB、请求 81MB。
- 服务（L22-L24）：端口 8081、优雅停机。
- 管理端点（L26-L43）：暴露 `health,info,prometheus`；启用 probes；liveness 仅 `livenessState`，readiness 为 `readinessState,db,redis`（L43）；L39 注释明确 Kafka/Rabbit 不入门控。
- MyBatis（L45-L47）：`arg-name-based-constructor-auto-mapping: true`。
- 安全与内部（L49-L54）：`btxt.security.jwt-secret` 有 dev 兜底、`access-ttl-seconds: 900`；`btxt.internal.secret` 默认空；`btxt.python.base-url` 默认空。
- 业务参数（L57-L78）：注册开关默认 true、管理员引导账号默认空、上传目录 `/data/uploads`、订单超时 15 分钟且轮询 60s、退款窗口 168h、outbox 轮询 2s、配额预占估算 500 与 TTL 30 分钟、过期轮询 60s、秒杀轮询 30s、对账 cron `0 0 2 * * *`。

## 依赖与契约

读取方均有代码证据：`SecurityConfig`（jwt-secret）、`JwtIssuer`（access-ttl-seconds）、`AuthController`（registration-enabled）、`AdminBootstrap`（bootstrap-admin.*）、`InternalHmacFilter`/`PythonImportClient`（internal.secret、python.base-url）、`FileStorage`（uploads.dir）、`OrderTimeoutJob`（order.timeout-*）、`RefundService`（payment.refund-window-hours）、`QuotaService`（quota.*）、`ReconService`（recon.cron）。Redis 配置与 readiness 分组对应 `spring-boot-starter-data-redis`。

## 风险与边界

- `jwt-secret` 的 dev 兜底值 `dev-only-jwt-secret-change-me-...`（L51）是公开占位值，prod profile 下被 `SecurityConfig` 拒绝并抛 `IllegalStateException`。
- `internal.secret` 默认空时 HMAC 过滤器不强制验签（仅 local profile 直通、其余 fail-closed 语义在过滤器内），空值本身不等于关闭保护。
- 多个轮询值（L66、L70、L74、L76）写死不可 env 覆盖，运维只能改配置文件重建镜像。
