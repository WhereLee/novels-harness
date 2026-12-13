# 2026-12-14 G0-C2 readiness 探针（依赖清单 MySQL/Redis，Kafka/Rabbit 不门控）证据

- 执行窗口：2026-12-14 00:11–00:27 CST（服务器日志 UTC，`2026-12-13T16:11–16:27Z`，同一时间）。
- 环境：Windows 本机仅编辑 + 文本校验（JDK 17，无 docker）；Java 21 构建/测试/运行全部在服务器执行（`ssh -i ~/.ssh/<key> root@<ecs-host>`），构建镜像 `maven:3.9-eclipse-temurin-21`（复用 `/root/.m2`），运行镜像 `eclipse-temurin:21-jdk`。未修改 `/root/workspace/btxt-v2`，未重启/变更既有 `btxt-foundation-*` 栈，git 只读。

## 1. 契约摘录

- 锚点 E02（`docs/CONFORMANCE_ANCHORS_20261213.md` 行 74）：健康与生命周期：**readiness 依赖清单=MySQL/Redis（Kafka/Rabbit 降级不门控支付）**；优雅停机；restart/限额/healthcheck。目标证据 E2。
- 冻结架构 §11（`docs/ARCHITECTURE_foundation.md` 行 238）：**Actuator：`/actuator/health/{liveness,readiness}` 内网**；Prometheus 端点内网，可选 profile。
- 计划 G0：readiness 依赖清单；派单 `docs/AGENT_PLAYBOOK_5Y_20261213.md` §11 G0-C2：readiness 依赖清单（MySQL/Redis；Kafka/Rabbit 不门控），验收 UP/DOWN 行为测试、依赖降级不误杀。

## 2. 改动清单

| 文件 | 类别 | 说明 |
|---|---|---|
| `platform/foundation-app-core/pom.xml` | 修改 | 增加 `org.springframework.boot:spring-boot-starter-data-redis`（版本由父 pom Boot 4.2.0 BOM 管理），提供 Lettuce 客户端与 redis 健康指示器 |
| `platform/foundation-app-gateway/pom.xml` | 修改 | 同上 |
| `platform/foundation-app-core/src/main/resources/application.yml` | 修改 | `spring.data.redis.host=${REDIS_HOST:redis}`、`port=${REDIS_PORT:6379}`、`connect-timeout/timeout=2s`；`management.endpoint.health.probes.enabled=true`；`group.liveness.include=livenessState`、`group.readiness.include=readinessState,db,redis`；`show-details` 不设置（默认 never） |
| `platform/foundation-app-gateway/src/main/resources/application.yml` | 修改 | 同上，`group.readiness.include=readinessState,redis`（网关无 DB） |
| `platform/foundation-app-core/src/test/java/.../core/ApplicationConfigYamlTest.java` | 修改 | +2 用例：探针分组/Redis 配置断言；`spring.data.redis.*` 经 `DataRedisAutoConfiguration` 真实绑定到 `DataRedisProperties`/`LettuceConnectionFactory` |
| `platform/foundation-app-gateway/src/test/java/.../gateway/GatewayApplicationConfigYamlTest.java` | 修改 | +1 用例：网关探针分组（readiness 仅 redis）与 Redis 配置断言 |
| `docs/evidence/2026-12-14-g0-c2-readiness.md` | 新增 | 本证据 |

未改：compose（base/prod）、runbook、Dockerfile、主源码、STATE、锚点、PLAN、scripts。

### 2.1 Boot 4.2.0 属性名与健康指示器核实（以实际 jar 为准）

- `spring-boot-data-redis-4.2.0.jar` 的 `spring-configuration-metadata.json`：前缀为 **`spring.data.redis`**（`host` 默认 `localhost`、`port` 默认 6379），即 Boot 4 仍是 `spring.data.redis.*`（`spring.redis.*` 仅为旧键元数据）。
- 同 jar 的健康自动配置 `DataRedisHealthContributorAutoConfiguration`：bean 名 `redisHealthContributor`（别名 `redisHealthIndicator`），`@ConditionalOnEnabledHealthIndicator("redis")`；`management.health.redis.enabled` 默认 true。故分组 `include` 中的指示器名为 **`redis`**。
- `spring-boot-health-4.2.0.jar`：分组属性为 `management.endpoint.health.group.<name>.include/show-details`；探针分组名 `liveness`/`readiness`，状态指示器名 `livenessState`/`readinessState`（与 Boot 3 一致）。

### 2.2 有意的附加配置（偏差说明）

首轮行为验证（见 §4.3）发现：Redis 停止时 readiness 请求被 Lettuce 默认 60s 超时阻塞、MySQL 停止时被 Hikari 默认 `connectionTimeout=30s` 阻塞，作为探针延迟过长。因此给新引入的 Redis 客户端显式加 `connect-timeout: 2s`、`timeout: 2s`（仅影响本单新引入的 Redis 客户端，不改 Hikari/DB 行为）。MySQL（`db`）的 30s 阻塞属 Hikari 全局配置，超出本单范围，列入 §7 未解问题。

## 3. 单元测试（服务器执行，普通 `mvn test`，不依赖 Docker/Redis/MySQL）

```bash
# 源码同步：工作区 platform/（含 G0-C/G0-G 未提交改动，排除 target/）打包到 /tmp/g0c2-1797178592
docker run --rm -v /tmp/g0c2-1797178592/platform:/src -v /root/.m2:/root/.m2 -w /src \
  maven:3.9-eclipse-temurin-21 \
  mvn -B -ntp test -pl foundation-app-core,foundation-app-gateway -am
```

最终结果（裁剪，绿）：

```text
[INFO] Running com.btxt.foundation.core.config.ProdProfileFailFastTest
[INFO] Running com.btxt.foundation.core.ApplicationConfigYamlTest
[INFO] Running com.btxt.foundation.core.internal.PythonImportClientWireTest
[INFO] Tests run: 13, Failures: 0, Errors: 0, Skipped: 0        # core（原 11 + 新 2）
[INFO] Running com.btxt.foundation.gateway.GatewayApplicationConfigYamlTest
[INFO] Running com.btxt.foundation.gateway.WsTicketServiceTest
[INFO] Running com.btxt.foundation.gateway.GatewayCorsConfigTest
[INFO] Running com.btxt.foundation.gateway.ProdProfileFailFastTest
[INFO] Tests run: 18, Failures: 0, Errors: 0, Skipped: 0        # gateway（原 17 + 新 1）
[INFO] BUILD SUCCESS
[INFO] Total time:  23.318 s
```

合计 31 项全绿（既有 28 项回归 + 新增 3 项）。未新增 Testcontainers IT；`spring.data.redis.*` 绑定用 `ApplicationContextRunner` + `DataRedisAutoConfiguration`（只建连工厂，不发起连接），无 Redis 也可跑。

## 4. 行为验证（E2，真实进程 `java -jar`，一次性容器环境）

构建：`mvn -B -ntp -q -DskipTests -pl foundation-app-core,foundation-app-gateway -am package`（服务器容器内，`PKG_EXIT=0`）。

一次性资源（全部无宿主端口映射）：`docker network create g0c2-net`；`g0c2-mysql`（`mysql:8.4.13`，`MYSQL_DATABASE=foundation`、用户 `btxt`，合成密码）；`g0c2-redis`（`redis:8.12.2`）。核心进程以 `REDIS_HOST=g0c2-redis`（env 覆盖，同时证明占位符覆盖生效）、`SPRING_DATASOURCE_URL=jdbc:mysql://g0c2-mysql:3306/foundation?...` 启动，Flyway 正常建表。

### 4.1 core（`g0c2-core-run`，日志 `Started CommerceCoreApplication in 14.002 seconds`，00:23:07 +08）

| # | 动作（UTC） | readiness（HTTP / body） | liveness（HTTP / body） |
|---|---|---|---|
| C1 | 基线 16:23:17 | 200 / `{"status":"UP"}` | 200 / `{"status":"UP"}` |
| C2 | 16:23:18 `docker stop g0c2-redis` | **503 / `{"status":"DOWN"}`**（16:23:20，约 2s） | 200 / `{"status":"UP"}` |
| C3 | 16:23:21 `docker start g0c2-redis` | **200 / `{"status":"UP"}`**（16:23:21 恢复） | — |
| C4 | 16:23:25 `docker stop g0c2-mysql` | **503 / `{"status":"DOWN"}`**（16:23:55，约 30s，Hikari 连接超时） | 200 / `{"status":"UP"}` |
| C5 | 16:23:55 `docker start g0c2-mysql` | **200 / `{"status":"UP"}`**（16:23:58 恢复） | — |
| C6 | 16:23:58 终态 | 200 / `{"status":"UP"}` | 200 / `{"status":"UP"}` |

结论：readiness 同时门控 MySQL 与 Redis（各自单独停机均 DOWN，恢复即 UP）；liveness 全程 UP，依赖故障不误杀进程。

### 4.2 gateway（`g0c2-gw-run`，无任何 Kafka 存在于 `g0c2-net`，日志 `Started QuotaGatewayApplication in 9.428 seconds`）

| # | 动作（UTC） | readiness（HTTP / body） | liveness（HTTP / body） |
|---|---|---|---|
| G1 | 基线（无 Kafka）16:24:33 | 200 / `{"status":"UP"}` | 200 / `{"status":"UP"}` |
| G2 | 16:24:34 `docker stop g0c2-redis` | **503 / `{"status":"DOWN"}`**（16:24:36，约 2s） | 200 / `{"status":"UP"}` |
| G3 | 16:24:37 `docker start g0c2-redis` | **200 / `{"status":"UP"}`**（16:24:37 恢复） | — |
| G4 | 16:24:37 终态 | 200 / `{"status":"UP"}` | 200 / `{"status":"UP"}` |

Kafka 不门控的直接证据：① `g0c2-net` 无 Kafka 容器；② 两个应用 jar 内 `kafka`/`rabbit|amqp` 相关条目计数均为 **0**（core 与 gateway 均无消息客户端依赖）；③ 上述 readiness 全程正常 UP。

### 4.3 首轮（未加 2s 超时前）观测（用于解释 §2.2）

Redis 停机：16:19:06 发出 stop，readiness 于 **16:20:06**（60s，与 Lettuce 默认命令超时 60s 相符）才返回 503；MySQL 停机：16:20:26 stop，16:20:56（30s，Hikari 默认 `connectionTimeout`）返回 503。加 `connect-timeout/timeout=2s` 后重跑为 §4.1 的约 2s。网关日志直接给出 2s 版原因：`io.lettuce.core.RedisCommandTimeoutException: INFO. Command timed out after 2 second(s)`。

### 4.4 健康详情不外泄

聚合端点（默认 `show-details=never`）：

```text
GET /actuator/health (core)    -> 200 {"groups":["liveness","readiness"],"status":"UP"}
GET /actuator/health (gateway) -> 200 {"groups":["liveness","readiness"],"status":"UP"}
```

无 `components`/依赖明细字段；分组端点仅 `{"status":"UP"|"DOWN"}`。

## 5. 清理记录

- `docker rm -f g0c2-core-run g0c2-gw-run g0c2-mysql g0c2-redis`（`RM_EXIT=0`）；`docker network rm g0c2-net`（`NET_EXIT=0`）；`docker ps -a` 中 `g0c2` 匹配数 **0**，`docker network ls` 无 `g0c2-net`。
- 服务器 `/tmp/g0c2-1797178592`（源码树/日志）、`/tmp/g0c2-1797178592.tar.gz`、`/tmp/g0c2-inspect`（jar 核对）已删除（`TMP_CLEAN`）；本机临时 tar 已删除。
- 既有栈未动：`btxt-foundation-commerce-core-1`（Up 10h）、`quota-gateway-1`（Up 8h）、`mysql/redis/kafka-1`（Up 12h，healthy）；全程未执行 compose up/down/restart。

## 6. 结论

- E02 readiness 依赖清单在真实进程上成立：core=`readinessState,db,redis`，gateway=`readinessState,redis`；各自依赖单停即 503/DOWN，恢复即 200/UP；liveness 组仅 `livenessState`，依赖故障不影响。
- Kafka/Rabbit 未进入任何探针分组（且两应用 classpath 无其客户端），无 Kafka 环境 readiness 仍 UP，满足"降级不门控支付"。
- 分组/liveness 端点经 `/actuator/health/**` 既有放行规则可达；`show-details` 默认 never 未改动。

## 7. 未解问题与观察

1. **MySQL 停机时 readiness 约 30s 才 DOWN**：`db` 指示器复用 Hikari 连接池（`connection-timeout=30s`），Boot 4 无逐指示器超时。收紧 Hikari 属应用全局 DB 行为（短暂抖动也会变失败），本单未改；建议 G0 闭合/H1 决策（例：Hikari `connection-timeout` 3–5s，或 readiness 增加独立 DB 探活）。
2. **compose/runbook 未引用探针端点与 `REDIS_HOST`**：按派单约束本单不改 compose/runbook；两服务默认走 compose 服务名 `redis:6379`，G0 闭合时统一更新健康检查为 `/actuator/health/readiness`（及 liveness 重启策略口径）。
3. **默认 `redis` 主机名仅间接证明**：临时网络无 `redis` DNS 名，行为验证用 `REDIS_HOST` 覆盖（同时证明覆盖生效）；compose 内服务名 `redis` 与默认值一致。
4. **Boot 4.2.0 元数据显示 `management.endpoint.health.probes.enabled` 默认已是 true**：仍按契约显式写 `true`，避免未来默认变化静默丢分组。
5. **Redis 健康检查对未 READY 的 Redis 会打 WARN 重连日志**（Lettuce ConnectionWatchdog），属预期噪声，不影响探针语义。

## 8. 编排者复核（2026-12-14，主 agent）

- 独立服务器复跑：将本地 `platform/`（含 G0-C/G/G-C2 改动，排除 target）打包到 `/tmp/g0c2rerun`，`mvn -B -ntp test -pl foundation-app-core,foundation-app-gateway -am` → `BUILD SUCCESS`（25.2s），无回归。
- 配置核对：两 pom 引入 `spring-boot-starter-data-redis`（BOM 管理）；core readiness=`readinessState,db,redis`、gateway readiness=`readinessState,redis`；liveness 仅 `livenessState`；Redis 连接/命令超时 2s；`show-details` 未开启；`/actuator/health/**` 既有放行。
- 证据核对：真实进程 UP→DOWN→UP 时间线与 HTTP 码完整；Kafka/Rabbit 不在分组且 jar 内相关依赖计数 0；临时资源清理 0 残留；既有栈未重启。
- 残余：MySQL 停机 readiness 约 30s 才 DOWN（Hikari 全局 `connection-timeout`，H1/容量阶段决策）；compose/runbook 的健康检查入口与默认 `redis` 主机名统一留 G0-H/H1。
