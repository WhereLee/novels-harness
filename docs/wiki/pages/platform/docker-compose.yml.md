# platform/docker-compose.yml

- sha256: d0b9e19b70cd1443cc866a8261e244592f624a149adc5f9382efc93a600e3d14
- category: config
- loc: 134
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

本地/联调基础设施与应用编排：定义 MySQL、Redis、Kafka 三个基础设施服务，以及 `apps` profile 下的 commerce-core（核心应用）与 quota-gateway（网关）两个应用容器，项目名 `btxt-foundation`（L1）。

## 关键实现

- MySQL（L4-L23）：`mysql:8.4.13`，mem_limit 1280m，utf8mb4/`utf8mb4_0900_ai_ci`（L9-L10），库名 `foundation`、用户 `btxt`，密码 `${MYSQL_PASSWORD:-btxt_dev}`、root `${MYSQL_ROOT_PASSWORD:-root_dev}`；healthcheck 用 `mysqladmin ping`（L19-L23）。
- Redis（L25-L36）：`redis:8.12.2`，`--appendonly yes`，healthcheck `redis-cli ping`。
- Kafka（L38-L63）：`apache/kafka:4.4.0` KRaft 单节点（broker+controller，L45），`PLAINTEXT://kafka:9092`（L47），复制因子均为 1（L52-L54）；healthcheck 用 `kafka-topics.sh --list`（L59）。
- commerce-core（L65-L98）：`profiles: ["apps"]`，用 `Dockerfile` 以 `APP_JAR=foundation-app-core/target/...jar` 构建；readiness 探针 `curl .../actuator/health/readiness`（L77），`stop_grace_period: 40s`（L83，覆盖 30s graceful）；数据源指向 `mysql:3306/foundation`（L86）；挂载 `uploads:/data/uploads`；依赖三基础设施全部 `service_healthy`（L92-L98）。
- quota-gateway（L100-L128）：镜像构建同一 Dockerfile，发布 `8080:8080`（L118-L119），`PYTHON_AI_BASE_URL` 与 `COMMERCE_CORE_BASE_URL=http://commerce-core:8081`（L123-L124），等 core 健康后启动（L125-L128）。
- 卷（L130-L134）：mysql-data、redis-data、kafka-data、uploads。

## 依赖与契约

应用配置通过环境变量覆盖 Spring 配置：`SPRING_DATASOURCE_*`、`BOOKFRIEND_INTERNAL_AUTH_SECRET`（默认 `dev-secret`，L89/L122）、`PYTHON_AI_BASE_URL`、`COMMERCE_CORE_BASE_URL`。网关 readiness 只依赖 Redis（无 DB），核心 readiness 依赖 db+redis，与两份 application.yml 的 health group 定义一致。

## 风险与边界

- 默认口令与内部密钥均为弱默认值（`btxt_dev`/`root_dev`/`dev-secret`），仅适合本地；生产须用 overlay（docker-compose.prod.yml）注入。
- commerce-core 未发布宿主端口，仅集群内可达；网关 8080 是唯一入口。
- 多实例场景下 Kafka 单节点复制因子 1 无高可用；mem_limit 与 JVM `MaxRAMPercentage=60` 的叠加需按 896m/640m 核算堆上限。
