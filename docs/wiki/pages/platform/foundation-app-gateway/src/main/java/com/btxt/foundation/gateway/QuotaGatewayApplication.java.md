# platform/foundation-app-gateway/src/main/java/com/btxt/foundation/gateway/QuotaGatewayApplication.java

- sha256: 9cc88d15c85d9facf2e405ec8985489d95ef39888682cfeec71597cbbc2da61d
- category: code
- loc: 14
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

网关应用的 Spring Boot 启动入口：把组件扫描范围限定在 `com.btxt.foundation.gateway` 包，并显式排除数据源自动配置，使网关在无数据库连接的环境下也能启动。

## 关键实现

- 注解（L7-L8）：`@SpringBootApplication(scanBasePackages = "com.btxt.foundation.gateway", exclude = DataSourceAutoConfiguration.class)`。
- 扫描范围：只扫 gateway 包，故意不包含同前缀的 account/catalog/order 等模块（与 core 启动类的全前缀扫描形成对照）。
- 排除项（L5、L8）：`org.springframework.boot.jdbc.autoconfigure.DataSourceAutoConfiguration`，因此不创建 `DataSource`。
- 入口（L11-L13）：`SpringApplication.run(QuotaGatewayApplication.class, args)`，无自定义初始化。

## 依赖与契约

依赖 Spring Boot 自动配置；因排除数据源，任何需要 `DataSource` 的 bean（如 MyBatis 的 `@Mapper` 扫描）都不会在网关进程内生效，网关只能通过 `GatewayUpstream` 走 HTTP 访问 core。类名含 `Quota` 但职责是网关入口，命名与模块语义不完全一致。未声明 `@EnableScheduling`。

## 风险与边界

- 排除数据源属于硬编码：若未来网关需要本地持久化（限流计数、票据存储），必须改本类并补齐数据源配置。
- 扫描范围只到 `gateway` 包，公共组件（如 `common.security.DevSecrets`）只能作为依赖库显式引用，无法被自动装配为 bean。
- 类名与模块职责不符，检索"网关启动类"时容易误判归属。
- 未发现其他显式风险。
