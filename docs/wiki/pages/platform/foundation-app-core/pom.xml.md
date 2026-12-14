# platform/foundation-app-core/pom.xml

- sha256: 1a25658383e34d5bc191a81c23ebd4e5db78a1f0f5dc2f812620720fe1964b78
- category: config
- loc: 141
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

核心应用打包模块：聚合 8 个 foundation 业务模块，并引入 MVC、OAuth2 资源服务器、Flyway、校验、Actuator、Redis、Prometheus、OpenAPI、MySQL 驱动与集成测试栈，产出可执行 jar。

## 关键实现

- 内部模块（L14-L53）：common、account、catalog、wallet、order、payment、flashsale、quota，逐个以 `${project.version}` 依赖。
- Web 与安全（L54-L61）：`spring-boot-starter-webmvc`、`spring-boot-starter-security-oauth2-resource-server`。
- 数据库迁移（L62-L69）：`spring-boot-starter-flyway` + `org.flywaydb:flyway-mysql`（均无版本，由 Boot BOM 管理）。
- 校验与运维（L70-L86）：validation、actuator、data-redis、`micrometer-registry-prometheus`；L78 注释说明 Redis 依赖同时服务 readiness 清单与 redis 健康指示器。
- 接口文档（L87-L91）：`springdoc-openapi-starter-webmvc-ui` 显式钉 3.3.0。
- 运行时驱动（L92-L96）：`mysql-connector-j`，scope runtime。
- 测试（L97-L118）：starter-test、starter-webmvc-test（test）；testcontainers-mysql 与 testcontainers-junit-jupiter 2.0.5（test）。
- 构建（L121-L140）：spring-boot-maven-plugin 打包；maven-failsafe-plugin 绑定 `integration-test` 与 `verify`。

## 依赖与契约

本模块是业务模块的唯一组装点：所有业务包在 foundation-* 中编译，本模块负责把它们打进同一进程。Flyway 迁移脚本位于同模块 `src/main/resources/db/migration`（V1-V10），由 starter-flyway 在应用启动时按版本号顺序执行，schema 契约与这些 SQL 一致。

## 风险与边界

- 大量 starter 未写版本，完全跟随父 POM 的 Boot 4.2.0 BOM；springdoc 3.3.0 与 testcontainers 2.0.5 属独立版本线，Boot 升级不会自动同步。
- failsafe 未配置 include，集成测试类需符合 failsafe 默认命名（`*IT`/`IT*`）才被拾取。
- `mysql-connector-j` 为 runtime scope，编译期直接引用驱动符号会失败。
- 未声明 spring-boot-starter-jdbc 而依赖 MyBatis starter 传递引入数据源；未发现其他显式风险。
