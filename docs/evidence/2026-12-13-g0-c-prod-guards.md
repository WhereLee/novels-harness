# 2026-12-13 G0-C F20/F05a 生产护栏证据（prod profile / 双进程密钥 fail-fast / CORS 配置化 / TZ / 优雅停机配置）

## 1. 依据与范围

- 冻结契约 `docs/ARCHITECTURE_foundation.md`：
  - §10 行 230：HMAC 双端常量时间比较、nonce 去重、时钟偏移告警；**生产 profile 下 `BOOKFRIEND_INTERNAL_AUTH_SECRET` 缺失即启动失败，禁止直通；网关未配置密钥不得调用 Python（dev 本地直通仅限 `local` profile）**。
  - §12 行 262：**时区 Asia/Shanghai**；NTP 由宿主 chrony 保证（HMAC 时间窗依赖）。
- 锚点 `docs/CONFORMANCE_ANCHORS_20261213.md`：F20（§10/§12：prod profile、双进程密钥 fail-fast、CORS 配置化、时钟 TZ 口径，目标 E2）、F05a（§230 HMAC 常量时间、±300s、生产 fail-fast，E2）。
- 派单：`docs/AGENT_PLAYBOOK_5Y_20261213.md` §11 G0-C；计划 `docs/PLAN_5Y_UPGRADE_20261213.md` G0 段（缺密钥两进程启动失败、prod 冒烟）。
- 环境：Windows 本机（JDK 17，仅编辑 + Python 校验）；Java 21 编译/测试/运行全部在服务器执行（`ssh -i ~/.ssh/<key> root@<ecs-host>`，镜像 `maven:3.9-eclipse-temurin-21`：Maven 3.9.16 / Temurin 21.0.12.1，复用 `/root/.m2`；运行镜像 `eclipse-temurin:21-jdk` 21.0.13.1）。未修改 `/root/workspace/btxt-v2`，未重启任何既有服务，未执行 `docker compose up`；临时容器/网络已清理（见 §6）。git 只读。

## 2. 改动清单

| 文件 | 类别 | 说明 |
|---|---|---|
| `platform/foundation-app-core/src/main/resources/application.yml` | 修改 | 增加 `spring.jackson.time-zone: Asia/Shanghai`、`spring.lifecycle.timeout-per-shutdown-phase: 30s`、`server.shutdown: graceful` |
| `platform/foundation-app-core/src/main/resources/application-prod.yml` | 新增 | prod profile 激活路径；把 JWT / 内部密钥 dev 兜底显式置为 `${...:}` 空串，缺 env 时由守卫启动失败 |
| `platform/foundation-app-core/src/main/java/com/btxt/foundation/core/config/SecurityConfig.java` | 修改（必要） | prod 守卫从仅查 `dev-only` 前缀改为 `null/blank/前缀` 三判——prod yml 提供空串时仍视为缺失（否则空串可绕过 fail-fast） |
| `platform/foundation-app-gateway/src/main/resources/application.yml` | 修改 | 同上时区/停机三项；新增 `btxt.gateway.cors.allowed-origins`（逗号分隔，默认保留既有 dev origins `http://localhost:5173,http://127.0.0.1:5173`，可用 `BTXT_GATEWAY_CORS_ALLOWED_ORIGINS` 覆盖） |
| `platform/foundation-app-gateway/src/main/resources/application-prod.yml` | 新增 | prod profile 激活路径；JWT / 内部密钥 / CORS 白名单 dev 兜底全部置空 |
| `platform/foundation-app-gateway/src/main/java/com/btxt/foundation/gateway/GatewaySecurityConfig.java` | 修改 | CORS 白名单改为注入属性（静态硬编码删除）；prod 下白名单为空、含 `localhost`/`127.0.0.1`、含 `*` 均在启动期抛 `IllegalStateException`；JWT 守卫补 blank 判定 |
| `platform/docker-compose.yml` | 修改（仅 TZ 行） | `commerce-core` / `quota-gateway` 各加 `TZ: Asia/Shanghai`；`mem_limit` 未动（保持 G0-B 口径 896m/640m） |
| `platform/foundation-app-core/src/test/java/.../core/config/ProdProfileFailFastTest.java` | 新增 | 7 用例：core JWT / 内部密钥 prod 上下文启动失败 + prod 有密钥通过 + 非 prod 直通不变 |
| `platform/foundation-app-core/src/test/java/.../core/ApplicationConfigYamlTest.java` | 新增 | 3 用例：base yml 时区/停机三项、prod yml 无 dev 兜底、`spring.jackson.time-zone` 真实绑定（JacksonProperties） |
| `platform/foundation-app-gateway/src/test/java/.../gateway/ProdProfileFailFastTest.java` | 新增 | 7 用例：网关 JWT / CORS 空 / CoreInternalClient / MuxProxyHandler prod 启动失败 + prod 有密钥通过 + 非 prod 直通不变 |
| `platform/foundation-app-gateway/src/test/java/.../gateway/GatewayCorsConfigTest.java` | 新增 | 6 用例：dev 默认 origins、prod 自定义 origins、prod 空/localhost/127.0.0.1/`*` 拒绝 |
| `platform/foundation-app-gateway/src/test/java/.../gateway/GatewayApplicationConfigYamlTest.java` | 新增 | 2 用例：base yml 时区/停机/CORS 默认、prod yml 无 dev 兜底 |
| `docs/evidence/2026-12-13-g0-c-prod-guards.md` | 新增 | 本证据 |

未改：STATE、锚点清单、PLAN、`scripts/resource_budget_check.py`、预算文档、G0-A 文件、`platform/Dockerfile`、其他模块源码。compose 的 5 个 `mem_limit`/Kafka 堆为 G0-B 既有改动，本单 diff 仅新增两个 `TZ` 行。

## 3. prod profile 激活路径

- 激活方式：部署环境注入 `SPRING_PROFILES_ACTIVE=prod`，Spring Boot 自动加载 `application-prod.yml`（两份 profile 文件即激活路径；compose 按本单约束只加 TZ 行，profile/env 注入归 G0-D runbook）。
- prod 文件把 base yml 的 dev 兜底覆盖为空占位：`btxt.security.jwt-secret`、`btxt.internal.secret`（core）、`btxt.gateway.context-secret`、`btxt.gateway.cors.allowed-origins`（gateway），缺失 env 解析为空串。
- 守卫键控于 `Environment.matchesProfiles("prod")` + 空/`dev-only` 前缀（JWT）/ 空（内部密钥）/ 空/本机/通配（CORS），在 bean 构造期抛 `IllegalStateException` → `SpringApplication` 启动失败（进程 exit 1）。
- 激活真实生效的直接证据：网关场景 C（JWT 与内部密钥已给、CORS env 缺失）报错是 **"CORS 白名单不得为空"**——该空值只能来自 `application-prod.yml` 对 base 默认 `localhost` 的覆盖，证明 prod profile 文件确被加载。
- dev 默认行为未变：无 profile、无任何密钥 env 时 core/gateway 均正常启动（场景 F/K）。

## 4. 测试（服务器执行，排除 target 打包上传到 `/tmp/g0c-1797176289`）

命令（基线用同一份 `platform` 源码的改前副本 `/tmp/g0c-base-1797176118`）：

```bash
docker run --rm -v <dir>/platform:/src -v /root/.m2:/root/.m2 -w /src \
  maven:3.9-eclipse-temurin-21 \
  mvn -B -ntp test -pl foundation-app-core,foundation-app-gateway -am
```

基线（改动前，绿）：core `Tests run: 1`、gateway `Tests run: 2`，`BUILD SUCCESS`（8.703 s）。

改动后最终结果（绿，裁剪）：

```text
Tests run: 7 ... com.btxt.foundation.core.config.ProdProfileFailFastTest
Tests run: 3 ... com.btxt.foundation.core.ApplicationConfigYamlTest
Tests run: 1 ... com.btxt.foundation.core.internal.PythonImportClientWireTest
Tests run: 11, Failures: 0, Errors: 0, Skipped: 0          # core
Tests run: 2 ... com.btxt.foundation.gateway.GatewayApplicationConfigYamlTest
Tests run: 2 ... com.btxt.foundation.gateway.WsTicketServiceTest
Tests run: 6 ... com.btxt.foundation.gateway.GatewayCorsConfigTest
Tests run: 7 ... com.btxt.foundation.gateway.ProdProfileFailFastTest
Tests run: 17, Failures: 0, Errors: 0, Skipped: 0          # gateway
BUILD SUCCESS
Total time:  21.767 s
```

新增 25 个单测（core 10 + gateway 15），无 MySQL 依赖；其中上下文失败用 `ApplicationContextRunner`（Spring Boot 4.2.0），失败断言取 `NestedExceptionUtils.getMostSpecificCause` 的 `IllegalStateException` 消息。

过程偏差（已修复，保留记录）：
1) 首轮 `muxHandlerPassesGuardWhenProdAndSecretProvided` 传参漏了 `secret`（位置参数写成空串），测试按预期失败——恰证明 MuxProxyHandler 守卫有效；修正后绿。
2) 时区行为测试原用 `spring.jackson.serialization.write-dates-as-timestamps=false`，Boot 4/Jackson 3.1.8 该开关迁至 `DateTimeFeature`、`SerializationFeature` 已无此枚举，绑定报错；改为断言 `JacksonProperties.getTimeZone().getID()=="Asia/Shanghai"`（属性真实绑定，绑定失败即测试红）。

## 5. 负控制与正控制（真实进程 `java -jar`，全部实际执行）

构建：`mvn -B -ntp -q -DskipTests -pl foundation-app-gateway|foundation-app-core -am package`（服务器容器内）。密钥值全部为合成值（`g0c-test-*-0123456789...`），证据不含任何真实密钥。

### 5.1 网关（`SPRING_PROFILES_ACTIVE=prod`，端口 `--server.port=0`）

| # | 场景 / env | 期望 | 实测 |
|---|---|---|---|
| A | prod，三密钥全缺 | 启动失败 | exit 1；`IllegalStateException: 生产环境必须设置 BOOKFRIEND_INTERNAL_AUTH_SECRET` |
| B | prod，JWT+CORS 已给，内部密钥缺 | 启动失败 | exit 1；`...必须设置 BOOKFRIEND_INTERNAL_AUTH_SECRET` |
| C | prod，JWT+内部密钥已给，CORS 缺 | 启动失败 | exit 1；`...必须设置 btxt.gateway.cors.allowed-origins（CORS 白名单不得为空）` |
| D | prod，内部密钥+CORS 已给，JWT 缺 | 启动失败 | exit 1；`...必须设置 BTXT_JWT_SECRET，禁止使用开发默认密钥` |
| E | prod，三密钥齐全 | 正常加载 | `Started QuotaGatewayApplication in 8.984 seconds`（45 s 超时终止，运行中） |
| F | 无 profile，无任何密钥（dev 默认） | 正常加载 | `Started QuotaGatewayApplication in 8.895 seconds` |

### 5.2 core（`java -jar`）

| # | 场景 / env | 期望 | 实测 |
|---|---|---|---|
| G | prod，两密钥全缺，MySQL 不可达 | 启动失败（守卫先于 DB） | exit 1；`...必须设置 BOOKFRIEND_INTERNAL_AUTH_SECRET` |
| H | prod，内部密钥已给，JWT 缺，MySQL 不可达 | 启动失败，但 DB 错误先于 JWT 守卫（bean 实例化顺序） | exit 1；Flyway `Unable to obtain connection from database: Communications link failure`——**不构成 JWT 证据**，故用临时 MySQL 重测（I） |
| I | prod，内部密钥已给，JWT 缺，MySQL 可达 | 启动失败于 JWT 守卫 | exit 1；`...必须设置 BTXT_JWT_SECRET，禁止使用开发默认密钥` |
| J | prod，两密钥齐全，MySQL 可达 | 正常加载 | `Started CommerceCoreApplication in 11.951 seconds` |
| K | 无 profile，无密钥（dev 默认），MySQL 可达 | 正常加载 | `Started CommerceCoreApplication in 12.235 seconds` |

临时 MySQL：一次性 `mysql:8.4.13` 容器 + 一次性网络 `g0c-net`（未映射宿主端口、未触碰既有 compose 栈/data 卷），用后 `docker stop`/`docker network rm` 清理。

### 5.3 CORS 单测负控制（GatewayCorsConfigTest，6/6 绿）

- dev 默认保留 `http://localhost:5173`、`http://127.0.0.1:5173`，`allowCredentials=true`。
- prod 自定义 `https://app.btxt.example.com, https://admin.btxt.example.com`（含空格裁剪）→ 仅这两个 origin。
- prod 空串 / 含 `localhost` / 含 `127.0.0.1` / `*` → 构造即抛 `IllegalStateException`。

### 5.4 配置与预算回归

- `docker compose --profile apps -f platform/docker-compose.yml config`：`CONFIG_EXIT=0`；`commerce-core` 与 `quota-gateway` 均渲染出 `TZ: Asia/Shanghai`；`mem_limit` 渲染值 `939524096`/`671088640`（=896m/640m，未变）。
- 本机 `python scripts/resource_budget_check.py`：`BUDGET PASS`，合计 6080 MiB（上限 6144）、Kafka `-Xmx512m`、`EXIT=0`（compose 仅加 TZ，不影响预算口径）。

## 6. 清理与服务器状态

- `g0c-*` 容器全部删除（`docker ps -a | grep ^g0c` → `NONE`）；`g0c-net` 网络与 `g0c-mysql` 容器已删除；`/tmp/g0c-1797176289`、`/tmp/g0c-base-1797176118` 保留为日志证据（仅合成密钥串）。
- `docker ps` 既有服务（btxt-foundation-mysql/redis/kafka/commerce-core/quota-gateway）全程未重启、未变更。

## 7. 未解问题与观察

1. **优雅停机只落配置，未做在途 SIGTERM 验证**（本单验收明确留给 G0 闭合验收）：`server.shutdown=graceful` + `spring.lifecycle.timeout-per-shutdown-phase=30s` 已在两 yml；Dockerfile `ENTRYPOINT [...]` 为 exec 形式（SIGTERM 直达 JVM），无 shell 包裹风险，但未实测 30s 在途完成。
2. **compose 未注入 `SPRING_PROFILES_ACTIVE`/prod 密钥/CORS env**：本单按约束只改 TZ 行；生产激活与密钥注入属 G0-D runbook/CI（否则 compose 默认仍跑 dev 语义，这是有意的 dev 默认保留）。
3. **core 进程级 JWT 负控制在无 DB 时不可隔离**（H：Flyway 先失败）；已用一次性 MySQL 补测 I。服务器最终结论以 I/J 为准。
4. **JWT 密钥强度未校验**（仅非空/非 dev 前缀）；密钥轮换 `kid` 双密钥窗口属 G2/G3。
5. **prod CORS 额外拒绝 `*`**：任务文本只要求空/localhost/127.0.0.1；`*` + `allowCredentials=true` 在 Spring 请求期必然抛错，故保守前移到启动期（超出任务一行的加固，如编排者不同意可回退，无其他依赖）。
6. 契约 §10 后半句"dev 本地直通仅限 `local` profile"在 Java 两端语义未收窄：当前非 prod 任一 profile 允许空内部密钥直通；收窄会改变 dev 默认行为（任务禁止），留待 G2/H5 决策。
7. 时区：容器层靠 `TZ: Asia/Shanghai`（glibc/JVM 识别）；未加 `-Duser.timezone` 等 JVM 参数，避免与 ENTRYPOINT 的 `-XX:MaxRAMPercentage=60` 形成双入口（无冲突也无必要）；Jackson 序列化时区由 `spring.jackson.time-zone` 固定，单测证明属性绑定到 `JacksonProperties`。
8. 证据命令与日志位于服务器 `/tmp/g0c-1797176289`（含 `*.log`、`compose-rendered.yml`），本机无法编译 Java 21，所有构建门禁以服务器输出为准。
9. 工作区存在并行任务（G0-D 的 `.github/workflows/foundation.yml`、`docs/ops/`、`docs/evidence/2026-12-13-g0-d-runbook-ci.md` 等）同时在改，本单未触碰这些文件，diff 核对无交集。

## 8. 编排者复核（2026-12-13，主 agent）

- 独立服务器复跑（临时树 `/tmp/g0c-1797176289`，`maven:3.9-eclipse-temurin-21`）：`mvn -B -ntp test -pl foundation-app-core,foundation-app-gateway -am` → core+gateway 28 项全绿，`BUILD SUCCESS`（14.5s）。
- 现场核对：无 `g0c-*` 容器残留；既有 compose 服务未重启。
- 配置/代码核对：prod yml 将 dev 兜底置空；core JWT 守卫补 blank 判定；gateway CORS 可配置且 prod 拒绝空/localhost/127.0.0.1/`*`；两 yml 已落 TZ 与 graceful；compose 仅加 TZ，mem_limit 保持 896m/640m。
- 验收定级：fail-fast 逻辑与测试为 E2；但部署激活路径（compose 未注入 `SPRING_PROFILES_ACTIVE=prod`，生产仍会跑 dev 语义）与真实 SIGTERM 在途验证未完成 → F20/F05a 暂不闭合，转 G0-G 补齐后重评。
