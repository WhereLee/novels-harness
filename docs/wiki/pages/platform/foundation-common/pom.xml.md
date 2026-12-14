# platform/foundation-common/pom.xml

- sha256: 884cb76400dc349ad88b4a2e73f9281ed8de1d92c883b5c981310d979248a3b7
- category: config
- loc: 38
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

公共库模块 POM：全部业务模块与两个应用模块的基础依赖，提供 Spring Boot 基础容器、MyBatis、Spring Web 与 Servlet API（provided），是依赖图的叶子。

## 关键实现

- 容器基座（L14-L17）：`spring-boot-starter`（无 web server 语义，仅核心容器）。
- 持久层（L18-L22）：`org.mybatis.spring.boot:mybatis-spring-boot-starter:4.1.0`，版本显式钉住，不随 Boot BOM。
- Web 抽象（L23-L26）：`org.springframework:spring-web`（版本由 BOM 管理），提供 HTTP 语义类型但不引入 servlet 容器实现。
- Servlet API（L27-L31）：`jakarta.servlet-api`，scope `provided`，运行时容器提供。
- 测试（L32-L36）：spring-boot-starter-test（test）。

## 依赖与契约

本模块是唯一被所有其他 foundation 模块依赖的节点（account/catalog/wallet/order/payment/flashsale/quota/app-core/app-gateway/contract 均声明它），因此这里升级 mybatis-spring-boot-starter 会全仓生效。`spring-web` + `provided` servlet 的组合意味着本模块可编译过滤器/拦截器等类型，但不能自行启动 web 容器；实测 common 内含 HMAC/密钥判定等被 app-core 过滤器使用的类。

## 风险与边界

- `jakarta.servlet-api` 为 provided，一旦被误当作 runtime 依赖使用会在部署时缺类。
- mybatis starter 4.1.0 独立钉版本，与 Boot 4.2.0 BOM 的 mybatis 相关管理（如有）可能不一致，升级需人工对齐。
- 未声明 validation/actuator/redis 等能力，这些只由 app-core 与 app-gateway 各自引入；未发现其他显式风险。
