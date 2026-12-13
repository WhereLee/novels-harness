# 基座线版本矩阵（P1 冻结）

日期：2026-12-13。方法：只取官方发布说明、官方文档、Maven Central 与 Docker 官方镜像页；本地另以 Maven Central HEAD 请求逐个核验坐标存在性（9/9 返回 200）。

## 冻结矩阵

| 组件 | 冻结版本 / 坐标 / 镜像 tag | 依据 |
|---|---|---|
| Spring Boot | 4.2.0（GA；Framework 7.1.0 / Security 7.2.0 由 BOM 管理） | https://api.spring.io/projects/spring-boot/releases ; https://github.com/spring-projects/spring-boot/wiki/Spring-Boot-4.2-Release-Notes |
| JDK | 21（官方基线 17，支持到 27） | https://docs.spring.io/spring-boot/system-requirements.html |
| MyBatis | `org.mybatis.spring.boot:mybatis-spring-boot-starter:4.1.0` | https://mybatis.org/spring-boot-starter/mybatis-spring-boot-autoconfigure/ |
| 迁移 | Flyway 12.11.0，必须用 `spring-boot-starter-flyway`；`mysql-connector-j` 26.10.0 | https://docs.spring.io/spring-boot/appendix/dependency-versions/coordinates.html |
| 测试 | JUnit 5 + Testcontainers 2.0.5；坐标改为 `org.testcontainers:testcontainers-mysql` / `testcontainers-kafka` / `testcontainers-junit-jupiter`；Redis 用 `com.redis:testcontainers-redis:2.2.4` | 同上 |
| 镜像 | `mysql:8.4.13`；`redis:8.12.2`；`apache/kafka:4.4.0`（默认单节点 KRaft，无 ZooKeeper） | https://github.com/docker-library/docs/blob/master/mysql/README.md ; https://github.com/docker-library/docs/blob/master/redis/README.md ; https://github.com/apache/kafka/blob/trunk/docs/getting-started/docker.md |
| 调度锁 | `net.javacrumbs.shedlock:shedlock-spring:7.12.0`（7.x 官方测至 Boot 4.x） | https://github.com/lukas-krecan/ShedLock |
| OpenAPI | `org.springdoc:springdoc-openapi-starter-webmvc-ui:3.3.0`（仅 3.x 支持 Boot 4；2.x 会启动失败） | https://springdoc.org/ |
| JWT | `spring-boot-starter-security-oauth2-resource-server` + Nimbus（`NimbusJwtDecoder.withSecretKey` / `NimbusJwtEncoder`，HS256），不引入 jjwt | Boot 4.2 BOM |
| 构建 | `maven-compiler-plugin:3.16.0`；`spring-boot-maven-plugin:4.2.0`；Maven 3.9.x | Release Notes |
| CI | `actions/checkout@v7`、`actions/setup-java@v5`、`actions/setup-python@v6`、`actions/upload-artifact@v7`；ubuntu-latest 自带 Docker，Testcontainers 直接可用（修订 2026-12-13：setup-java 由 v6 改 v5，upload-artifact 由 v4 升 v7，见 DECISIONS D04 修订） | GitHub Actions 各仓库 releases |

## Boot 4 坐标与行为变化（本项目相关）

- Web 用 `spring-boot-starter-webmvc`（`starter-web` 仅保留为 deprecated 别名）；Undertow 已移除。
- Flyway / Liquibase 必须换 `starter-flyway` / `starter-liquibase`。
- Jackson 3 为主，Jackson 2 仅 deprecated 兼容；不写依赖 Jackson 2 的自定义 `ObjectMapper` 配置。
- Testcontainers 2.x artifact 更名，旧 `org.testcontainers:mysql` 不再使用。
- Buildpacks 默认 builder 变更且与 Spring Cloud Bindings 不兼容；本项目走 Dockerfile/Jib 构建，不受影响。

## 风险与处置（仅有据项）

1. **已实证解除（2026-12-13）**：MyBatis 4.1.0 + Boot 4.2.0 最小应用启动成功，`SqlSessionFactory` 装配非空（H2 数据源，启动 8.86s）。剩余：MySQL Testcontainers 组合在 P3 集成测试复核。
2. **已实证解除（2026-12-13）**：springdoc 3.3.0 + Boot 4.2.0 运行时加载成功，`/v3/api-docs` 返回 200（OpenAPI 3.1.0）。
3. Kafka 4.4.0 单节点 KRaft 以 `KAFKA_*` 环境变量覆盖；静态仲裁使用 `KAFKA_CONTROLLER_QUORUM_VOTERS`。处置：compose 以官方 docker.md 示例为准，不凭记忆。
4. 镜像 tag 为当前最新补丁；升级仅在同一 minor 内进行，升级需跑全量门禁。

## 决策

按上表冻结。Boot 4.2.0 可按用户预设执行；必须遵守坐标迁移清单。任何版本调整以 P3 实证为准并更新 `docs/DECISIONS.md` V2-D04。
