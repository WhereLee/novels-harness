# platform/foundation-app-gateway/pom.xml

- sha256: b606803e7688b8a20c80050cd5c7d98a39e8414f065352c56b53718acf7e2a08
- category: config
- loc: 76
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

网关应用模块 POM：只依赖 foundation-common 与 Spring Boot 的 Web/安全/WebSocket/Actuator/Redis/Prometheus/OpenAPI starter，打包为独立的可执行 jar（无数据库访问依赖）。

## 关键实现

- 内部依赖（L14-L18）：仅 `foundation-common`，不引入任何业务域模块。
- Web 与安全（L19-L30）：`spring-boot-starter-webmvc`、`spring-boot-starter-security-oauth2-resource-server`、`spring-boot-starter-websocket`（L27-L30，网关多路复用转发需要）。
- 运维（L31-L43）：actuator、data-redis（L35 注释：readiness 清单含 Redis 并复用 redis 健康指示器）、micrometer-registry-prometheus。
- 文档（L44-L48）：springdoc-openapi-starter-webmvc-ui 3.3.0。
- 测试（L49-L53）：仅 starter-test。
- 构建（L56-L75）：spring-boot-maven-plugin + failsafe 绑定 `integration-test`/`verify`。

## 依赖与契约

网关与核心应用共享同一父 POM 的 Boot 4.2.0 BOM，但刻意不含 MyBatis、Flyway、MySQL 驱动和业务模块，因此网关无 schema 契约、无迁移执行；其运行契约是 `btxt.gateway.*` 配置（python/commerce 基址、context-secret、CORS 白名单），见同模块 application.yml。

## 风险与边界

- 无 `spring-boot-starter-validation`：网关侧不能使用 Bean Validation 注解校验入参，校验责任在核心或 Python 服务。
- 与 core 共享 springdoc 3.3.0 版本声明，两处独立维护，存在版本漂移。
- WebSocket starter 使网关具备长连接能力，但连接生命周期受 `btxt.gateway.mux-max-lifetime-minutes` 约束（见 application.yml），POM 层无额外限制；未发现其他显式风险。
