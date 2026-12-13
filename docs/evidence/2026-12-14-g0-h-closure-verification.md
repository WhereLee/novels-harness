# 2026-12-14 G0-H 闭合验收证据：真实 prod 冒烟、core SIGTERM 在途、全量 mvn verify、runbook 健康口径收口

- 执行窗口：2026-12-14 00:30–01:00 CST（服务器 UTC `2026-12-13T16:30–17:00Z`，同一时间）。
- 性质：本文件是 G0-H 任务（闭合验收剩余项）的执行记录，**不含闭合结论**；zero_blocking 裁决属独立审计（G0-I），完成声明由锚点清单生成。
- 环境：Windows 本机仅编辑 + 打包上传（无 docker，本机不联网装依赖）；Java 构建/运行/测试全部在服务器执行（`ssh -i ~/.ssh/<key> root@<ecs-host>`），构建镜像 `maven:3.9-eclipse-temurin-21`（JDK 21，复用 `/root/.m2`），运行镜像 `eclipse-temurin:21-jdk`。未修改 `/root/workspace/btxt-v2`，未重启/改动现有 `btxt-foundation-*` 栈，git 只读（无 commit/push）。
- 密钥纪律：全程使用合成值（`synth-g0h-*`），未使用任何真实密钥；证据不落 token 原文。

## 0. 契约与验收依据（摘录）

- 锚点 E02（`docs/CONFORMANCE_ANCHORS_20261213.md` D 节）：健康与生命周期：**readiness 依赖清单=MySQL/Redis（Kafka/Rabbit 降级不门控支付）；优雅停机；restart/限额/healthcheck**；阶段分界 **G0/H1**；证据等级 E2。
- 冻结架构 §10（`docs/ARCHITECTURE_foundation.md` 行 230）：生产 profile 下 `BOOKFRIEND_INTERNAL_AUTH_SECRET` 缺失即启动失败，禁止直通；密钥 env/secret 注入，日志与证据脱敏。
- 冻结架构 §11（行 238）：`/actuator/health/{liveness,readiness}` 内网。
- 冻结架构 §12（行 259/262）：只有 quota-gateway 发布端口；MySQL/Redis/Kafka 不映射宿主端口；健康检查=各服务 healthcheck + `depends_on: service_healthy`。
- 计划 G0 验收（`docs/PLAN_5Y_UPGRADE_20261213.md`）：缺密钥两进程启动失败（已完成，见 G0-C/G 证据）、**prod 冒烟**、**SIGTERM 在途完成**、预算表与水位门禁落盘（已完成）。
- 既有证据衔接：`2026-12-13-g0-c-prod-guards.md`（F20/F05a fail-fast）、`2026-12-13-g0-g-prod-activation-sigterm.md`（overlay + **gateway** SIGTERM）、`2026-12-14-g0-c2-readiness.md`（readiness 依赖清单）。

## 1. 源码同步与构建（服务器临时树）

```bash
# 本机：工作区 platform/（含 G0-C/G/C2 与本单新增的 core 测试夹具，排除 target/）
tar czf /tmp/g0h-<ts>.tar.gz --exclude=target -C platform .
scp /tmp/g0h-<ts>.tar.gz root@<ecs-host>:/tmp/
# 服务器：/tmp/g0h-1797179541/platform
docker run --rm -v /tmp/g0h-1797179541/platform:/src -v /root/.m2:/root/.m2 -w /src \
  maven:3.9-eclipse-temurin-21 \
  mvn -B -ntp -DskipTests package -pl foundation-app-core,foundation-app-gateway -am
# BUILD SUCCESS, 14.7s；产出 core/gateway fat jar（含 prod 守卫与 readiness 改动）
```

- 探针类隔离核对：两个 fat jar 内 `ShutdownProbe` 条目均为 **0**；仅 `target/test-classes/com/btxt/foundation/core/` 存在 `ShutdownProbeEndpoint.class`、`ShutdownProbeSecurityConfig.class`（禁止进入 src/main / prod 的约束成立）。

## 2. 任务 2：core SIGTERM 在途完成（E2）

### 2.1 夹具（仅测试类路径，新增 2 个文件）

| 文件 | 说明 |
|---|---|
| `platform/foundation-app-core/src/test/java/com/btxt/foundation/core/ShutdownProbeEndpoint.java` | `@RestController @Profile("shutdown-probe")`，`GET /probe/slow` sleep 5000ms，前后 INFO 日志；与网关 G0-G 夹具同构 |
| `platform/foundation-app-core/src/test/java/com/btxt/foundation/core/ShutdownProbeSecurityConfig.java` | 同 profile 独立 `securityFilterChain`（`@Order(1)`，`securityMatcher("/probe/**")`，仅放行探针）；其余请求仍走主链 |

两文件只在 `shutdown-probe` profile 激活时装配，不在任何 `@SpringBootTest`（未激活该 profile）中生效；不进入主源码、不影响 prod。

### 2.2 启动（test classpath，dev + shutdown-probe，临时 MySQL/Redis）

```bash
# 服务器一次性资源（见 §3.1）复用：g0h-mysql / g0h-redis（仅容器网络，无宿主端口）
docker run -d --name g0h-sigrun2 --network g0h-net -p 127.0.0.1:18082:18081 \
  -e SPRING_DATASOURCE_URL=jdbc:mysql://g0h-mysql:3306/foundation?... -e SPRING_DATASOURCE_USERNAME=btxt \
  -e SPRING_DATASOURCE_PASSWORD=<synth> -e REDIS_HOST=g0h-redis -e BTXT_UPLOADS_DIR=/tmp/uploads \
  -v /tmp/g0h-1797179541/platform:/src -v /root/.m2:/root/.m2 -w /src/foundation-app-core \
  maven:3.9-eclipse-temurin-21 \
  sh -c 'exec java -Xmx384m -cp "target/test-classes:target/classes:$(cat target/classpath.txt)" \
    com.btxt.foundation.core.CommerceCoreApplication --spring.profiles.active=dev,shutdown-probe --server.port=18081'
```

`exec` 使 JVM 成为容器 PID 1，与生产 `Dockerfile` 的 `ENTRYPOINT ["java", "-jar", "/app/app.jar"]` 语义一致。

### 2.3 真实 OS 信号与时间线（16:50 UTC，实际输出）

```text
SIGTERM_TEST2_START=16:50:20
PROBE_APP_READY http=200 body={"status":"UP"} polls=8 at 16:50:37
JAVA_PID=1
SIGTERM_SENT to 1 at 16:50:39
CURL PROBE_HTTP=200 PROBE_TIME=5.028603 body={"status":"probe-ok"}
CONTAINER_RUNNING=false waited=1s exit_code=143
TIMELINE sigterm_after_req_start=1.140982565s req_total=5.039990325s exit_after_sigterm=4.965519101s
```

关键日志（UTC，`docker logs -f` 实时捕获）：

```text
16:50:37.895 INFO [io-18081-exec-2] c.b.f.core.ShutdownProbeEndpoint : shutdown-probe: slow request start (sleep 5000 ms)
16:50:39.021 INFO [ionShutdownHook] o.s.boot.tomcat.GracefulShutdown : Commencing graceful shutdown. Waiting for active requests to complete
16:50:42.897 INFO [io-18081-exec-2] c.b.f.core.ShutdownProbeEndpoint : shutdown-probe: slow request done, responding 200
16:50:42.944 INFO [tomcat-shutdown] o.s.boot.tomcat.GracefulShutdown : Graceful shutdown complete
```

断言：SIGTERM 于请求开始后 1.14s 发出（请求仍在途），在途请求 **200 完成**（`{"status":"probe-ok"}`，总耗时 5.03s）；JVM 在 SIGTERM 后 **4.97s** 退出（<30s 生命周期上限），退出码 **143**=128+15（真实 TERM），日志时序为 start → Commencing graceful → 请求完成 → graceful complete。即 core 的 `server.shutdown=graceful` 在真实信号下成立。

### 2.4 首轮偏差披露（夹具问题，非应用缺陷）

首次尝试以 `sh -c 'java ...'`（无 `exec`）启动，`pgrep -f` 命中包装 `sh`（PID 1）而非 JVM，TERM 发给包装 shell 后请求被提前中断、容器与日志随后丢失，判为**测试夹具的信号目标误判**（生产镜像以 java 为 PID 1，不存在该包装层）。改用 `exec java`（java=PID 1）并实时捕获日志重跑，即 §2.3 的通过结果。未改任何主源码。

## 3. 任务 1：真实 prod 冒烟（E2）

### 3.1 一次性基础设施与端口（全部临时，未触碰现有栈）

```text
docker network create g0h-net
g0h-mysql: mysql:8.4.13（MYSQL_DATABASE=foundation、MYSQL_USER=btxt、合成密码；不映射宿主端口）
g0h-redis: redis:8.12.2（不映射宿主端口）
g0h-core / g0h-gw: 仅发布 127.0.0.1:18081 / 127.0.0.1:18080 供服务器本机 curl（现有栈 8080 不变）
```

两服务均以 **`SPRING_PROFILES_ACTIVE=prod`** 启动，注入合成 `BTXT_JWT_SECRET`、`BOOKFRIEND_INTERNAL_AUTH_SECRET`（core/gw 同值）、`BTXT_GATEWAY_CORS_ALLOWED_ORIGINS=https://g0h.btxt.example.com`；gateway 另设 `COMMERCE_CORE_BASE_URL=http://g0h-core:8081`。启动为 `eclipse-temurin:21-jdk java -jar`（§1 产物）。未经 compose up；现有 `btxt-foundation-*` 容器未重启。

### 3.2 HTTP 证据（16:35–16:37 UTC，逐条实测）

| # | 动作（时间） | HTTP | 响应摘要 |
|---|---|---|---|
| S1 | core readiness（16:36:09） | **200** | `{"status":"UP"}` |
| S2 | core liveness（16:36:09） | **200** | `{"status":"UP"}` |
| S3 | gateway readiness（16:36:23，无 Kafka 容器） | **200** | `{"status":"UP"}` |
| S4 | gateway liveness（16:36:23） | **200** | `{"status":"UP"}` |
| — | `docker inspect g0h-gw` env（16:36:23） | — | `COMMERCE_CORE_BASE_URL=http://g0h-core:8081`、`SPRING_PROFILES_ACTIVE=prod`、CORS 白名单命中 |
| S5 | 经网关 `POST /api/auth/register`（16:36:23） | **201** | `{"accessToken":…,"refreshToken":…,"tokenType":"Bearer","expiresInSeconds":900,"user":{"id":1,"username":"g0huser",…,"mustChangePassword":false}}`（token 原文不落盘） |
| S6 | 经网关 `POST /api/auth/login`（16:36:23） | **200** | 同结构（5 个字段） |
| S7 | 未认证 `GET /api/catalog/books`（经网关，16:36:24） | **401** | `{"code":"UNAUTHORIZED","message":"未认证",...,"request_id":…}` |
| S8 | 认证后 `GET /api/catalog/books`（经网关，16:36:24） | **502** | `{"code":"UPSTREAM_ERROR",...}`：`/api/**` 属 Python 上游，临时网络无 Python → 502 为预期语义（与 merge-gate 冒烟一致） |
| S7b | 未认证 `GET /commerce/catalog/books`（16:36:39） | **401** | 网关统一错误体 |
| S8b | 认证 `GET /commerce/catalog/books`（16:36:39） | **200** | `[]`（网关→core 代理成功；证明 `COMMERCE_CORE_BASE_URL` 生效） |
| S8c | 认证 `GET /api/harness/ping`（16:36:39） | **502** | 无 Python 上游预期体 |
| S8d | core 直连未认证 `GET /api/catalog/books`（16:36:39） | **401** | 空体（资源服务器拒绝） |
| S8e | core 直连认证 `GET /api/catalog/books`（16:36:39） | **200** | `[]`（core 侧 prod JWT 验签与网关同密钥打通端到端） |

启动日志：core `Started CommerceCoreApplication in 14.921 seconds`（16:36:08Z），Flyway `Successfully applied 10 migrations ... now at version v10`；gateway `Started QuotaGatewayApplication in 10.334 seconds`（16:36:21Z）。

结论（本任务范围内）：prod profile 下两服务真实进程 readiness/liveness 均为 200/UP；经网关注册 201、登录 200；未认证受保护端点 401；网关→core 代理 200，`COMMERCE_CORE_BASE_URL` 指向临时 core；未出现 prod fail-fast 误触发（三个合成必需变量齐备）。

## 4. 任务 3：全量构建门禁（服务器，Testcontainers）

```bash
docker run --rm --network host \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v /tmp/g0h-1797179541/platform:/src -v /root/.m2:/root/.m2 -w /src \
  maven:3.9-eclipse-temurin-21 mvn -B -ntp verify
```

- 结果：**BUILD SUCCESS**，`Total time: 03:04 min`（16:51:20–16:54:24Z）；reactor **12/12 SUCCESS**（聚合器 + 11 子模块）。Testcontainers 经挂载 socket + `--network host` 启动 `mysql:8.4.13`，跑完自动清理（`docker ps -a` 中无测试容器残留）。
- 计数（本次工作区含 G0-C/G/C2 改动与本单夹具）：

| 模块 | 单测 | IT（failsafe） | 明细 |
|---|---|---|---|
| foundation-app-core | **13** (0F/0E) | **8** (0F/0E) | 单测：ProdProfileFailFastTest 7 + ApplicationConfigYamlTest 5 + PythonImportClientWireTest 1；IT：QuotaFlashSaleFlowIT 2 + AccountFlowIT/CatalogFlowIT/PurchaseFlowIT/MyBatisMySqlIT/InternalContractIT/ReconFlowIT 各 1 |
| foundation-app-gateway | **18** (0F/0E) | **3** (0F/0E) | 单测：ProdProfileFailFastTest 7 + GatewayCorsConfigTest 6 + GatewayApplicationConfigYamlTest 3 + WsTicketServiceTest 2；IT：GatewayProxyIT 3 |
| foundation-contract | **10**（9 通过 + PythonLiveContractTest 1 跳过，无 `BTXT_PYTHON_BASE_URL` 环境变量） | — | HmacCanonicalTest 5 + ModuleBoundaryTest 4 + 跳过 1 |

- 其余 **8** 个库模块无测试类（11 个子模块中仅 core/gateway/contract 有测试；父聚合器非库模块不计）。合计测试用例 **52**（13+8+18+3+10），失败 0、错误 0、跳过 1（即实际执行 51、通过 51）。

## 5. 任务 4：runbook 收口（`docs/ops/RUNBOOK_20261213.md` §3）

- readiness 口径改为：core=`readinessState,db,redis`、gateway=`readinessState,redis`；Kafka/Rabbit 不进入任何探针分组（降级不门控支付）。
- 补 liveness 端点 `/actuator/health/liveness`（分组仅 `livenessState`，依赖故障不得作为重启判据）；§3 命令改为生产 overlay 组合 + 两服务各自 readiness/liveness 的 `docker compose exec ... curl` 实跑式。
- **JRE 镜像 curl 实测（C-B3 处置）**：生产 `Dockerfile` 基镜像为 `eclipse-temurin:21-jre`。编排者于 2026-12-14 在服务器执行 `docker run --rm eclipse-temurin:21-jre sh -c 'command -v curl; command -v bash; command -v wget; curl --version | head -1'`，输出 `/usr/bin/curl`、`/usr/bin/bash`、`/usr/bin/wget` 与 `curl 8.18.0 (x86_64-pc-linux-gnu) ...`；故 compose 应用 healthcheck 可直接使用 curl，无需改 Dockerfile。此前“`-jdk` 实测”的措辞不再作为依据。
- **明确未落地项（不写成已完成）**：应用容器（commerce-core/quota-gateway）的 docker healthcheck 与 restart 策略推迟到 H1（E02 的 G0/H1 分段）：当前 compose 仅 mysql/redis/kafka 有 healthcheck，应用容器无 healthcheck 段、无 restart 策略；H1 建议以 `/actuator/health/readiness` 为 healthcheck。
- §2 优雅停机引用补 core 本证据（网关 G0-G + core G0-H 双证据）；已知观察项（MySQL 停机 readiness 约 30s 才 DOWN，Hikari `connection-timeout`）在 §3 注明归 H1/容量阶段决策。

## 6. 清理记录

- `docker rm -f g0h-sigrun g0h-sigrun2 g0h-core g0h-gw g0h-mysql g0h-redis` → `docker ps -a | grep -c g0h` = **0**；`docker network rm g0h-net` → 网络列表中 g0h 匹配 **0**；Testcontainers 容器无残留。
- 既有 `btxt-foundation-*` 五容器全程未重启（脚本前后 `docker ps` 状态一致），未执行 compose up/down/restart。
- 服务器 `/tmp/g0h-1797179541`（源码树/构建产物/日志）与 `/tmp/g0h-*` 脚本/日志已删除（收尾核对输出 `TMP_CLEAN`）；本机临时 tar 已删除。
- 合成密钥仅存在于本证据文字（`synth-g0h-*` 前缀）与已删除的临时容器 env；无真实密钥、token 原文未落盘。

## 7. 未解问题与观察（不阻断本单，交 G0-I/H1）

1. **应用容器 healthcheck/restart 策略未落地**（compose 现状）：E02 的 restart/healthcheck 条目属 H1，runbook §3 已显式标注，避免被当作已完成。
2. **MySQL 停机时 readiness 约 30s 才 DOWN**：`db` 指示器复用 Hikari `connection-timeout=30s`，属应用全局 DB 行为，G0-C2 已登记，建议 H1/容量阶段以 Hikari idle/validation 或独立 DB 探活处理。
3. **S8 的 502**：临时网络无 python-ai，`/api/**` 认证请求返回 502/UPSTREAM_ERROR 属契约预期；Python 上游连通性由既有 merge-gate/跨语言证据覆盖，不在本单一性网络内重复。
4. **compose 全栈 prod 未在本单重跑**：本单按要求用一次性容器 + 临时端口验证 prod profile 进程行为；compose overlay 的正/负渲染已由 G0-G 证据覆盖（缺 env 非零失败、齐备退出 0）。
5. **SIGTERM 夹具的历史偏差**：§2.4 的首轮包装 shell 问题仅存在于测试启动方式；生产镜像 java 为 PID 1（§2.2 通过与生产一致的 `exec` 方式复现）。建议后续同类验证固定 `exec` 启动 + `docker logs -f` 实时留档。

## 8. 声明

本文件仅记录 G0-H 任务的四项执行结果（prod 冒烟、core SIGTERM 在途、全量 verify、runbook 口径）。**不构成 G0 闭合或 zero_blocking 结论**；G0 闭合由独立审计 G0-I 依锚点清单裁决。
