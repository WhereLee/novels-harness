# platform/docker-compose.yml

- sha256: a4c14362abcec7085204505c96105369ad036f2a8eb9d603f98a2881ced71d37
- category: config
- loc: 137
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

本地/联调基础设施与应用编排：定义 MySQL、Redis 两个默认基础设施服务与 `mq` profile 下的 Kafka（V2-D10 起默认不启动），以及 `apps` profile 下的 commerce-core（核心应用）与 quota-gateway（网关）两个应用容器，项目名 `btxt-foundation`（L1）。

## 关键实现

- MySQL（L4-L24）：`mysql:8.4.13`，`mem_limit: 768m`（L7，V2-D10 注释：默认 buffer pool 128M、实际 RSS 约 400-500MB，上限收紧到 768m 防失控），utf8mb4/`utf8mb4_0900_ai_ci`（L9-L11），库名 `foundation`、用户 `btxt`，密码 `${MYSQL_PASSWORD:-btxt_dev}`、root `${MYSQL_ROOT_PASSWORD:-root_dev}`；healthcheck 用 `mysqladmin ping`（L19-L24）。
- Redis（L26-L37）：`redis:8.12.2`，`mem_limit: 192m`，`--appendonly yes`，healthcheck `redis-cli ping`。
- Kafka（L39-L66）：`profiles: ["mq"]`（L41，V2-D10 注释：全代码库零引用、无生产者/消费者，默认不启动，需要时 `--profile mq` 拉起）；`apache/kafka:4.4.0` KRaft 单节点（broker+controller），`PLAINTEXT://kafka:9092`，`KAFKA_HEAP_OPTS=-Xmx512m`，`mem_limit: 1152m`，复制因子均为 1；healthcheck 用 `kafka-topics.sh --list`（L61-L66）。
- commerce-core（L68-L100）：`profiles: ["apps"]`，用 `Dockerfile` 以 `APP_JAR=foundation-app-core/target/...jar` 构建；readiness 探针 `curl .../actuator/health/readiness`（L79-L84，start_period 60s 覆盖 Flyway 迁移 + MySQL/Redis 就绪窗口，注释注明 kafka 依赖已移除）；`stop_grace_period: 40s`（L86，覆盖 Docker 默认 10s 停顿早于 30s graceful 上限杀进程的问题）；数据源指向 `mysql:3306/foundation`（L89）；挂载 `uploads:/data/uploads`；`depends_on` 只要求 mysql、redis 两个 `service_healthy`（L95-L99），kafka 依赖已删除（L100 注释）。
- quota-gateway（L102-L130）：镜像构建同一 Dockerfile，发布 `8080:8080`（L120-L121），`PYTHON_AI_BASE_URL` 与 `COMMERCE_CORE_BASE_URL=http://commerce-core:8081`（L125-L126），等 core readiness 健康后启动（L127-L130，契约 §12：网关最后启动）。
- 卷（L132-L136）：mysql-data、redis-data、kafka-data、uploads。

## 依赖与契约

应用配置通过环境变量覆盖 Spring 配置：`SPRING_DATASOURCE_*`、`BOOKFRIEND_INTERNAL_AUTH_SECRET`（默认 `dev-secret`，L92/L124）、`PYTHON_AI_BASE_URL`、`COMMERCE_CORE_BASE_URL`。网关 readiness 只依赖 Redis（无 DB），核心 readiness 依赖 db+redis，与两份 application.yml 的 health group 定义一致。`mq` profile 与 `scripts/compose-infra-check.sh` 的 `BTXT_INFRA_SERVICES` 约定配套：脚本检测到服务列表含 kafka 时自动追加 `--profile mq`。

## 风险与边界

- 默认口令与内部密钥均为弱默认值（`btxt_dev`/`root_dev`/`dev-secret`），仅适合本地；生产须用 overlay（docker-compose.prod.yml）注入。
- commerce-core 未发布宿主端口，仅集群内可达；网关 8080 是唯一入口。
- Kafka 一旦经 `--profile mq` 拉起，仍是单节点复制因子 1 无高可用；应用侧对其零引用，`mq` profile 只保证 compose 层可启动，不产生业务语义。
- mem_limit 与 JVM `MaxRAMPercentage=60` 的叠加需按 896m/640m 核算堆上限；MySQL 768m 上限在数据增长后可能先于磁盘耗尽触顶。
