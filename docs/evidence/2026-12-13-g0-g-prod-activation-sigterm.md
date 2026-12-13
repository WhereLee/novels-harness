# 2026-12-13 G0-G 生产激活（compose overlay）+ SIGTERM 在途优雅停机证据

- 说明：证据文件名按派单固定为 `2026-12-13`；实际执行窗口为 2026-12-14 00:03–00:07 CST（服务器日志时区 UTC，`2026-12-13T16:03–16:07Z`，二者为同一时间）。
- 依据：`docs/ARCHITECTURE_foundation.md` §10 行 230（生产 profile 缺 `BOOKFRIEND_INTERNAL_AUTH_SECRET` 即启动失败、禁止直通）；`docs/PLAN_5Y_UPGRADE_20261213.md` G0 验收（缺密钥两进程启动失败、prod 冒烟）；锚点 F20（E2）与 E02 优雅停机；派单 G0-G。

## 1. 环境与材料

- Windows 本机：仅编辑 + 文本校验（无 docker、JDK 17）。
- 服务器：`ssh -i ~/.ssh/<key> root@<ecs-host>`；Docker 29.10.2、Docker Compose v5.8.1；构建/运行镜像 `maven:3.9-eclipse-temurin-21`（JDK 21.0.12.1），复用 `/root/.m2`。
- 源码同步：工作区 `platform/`（**含 G0-C 未提交改动**）排除 `target/` 打包上传到服务器临时树 `/tmp/g0g-1797177739`；未修改 `/root/workspace/btxt-v2`。
- 全程未执行任何 `docker compose up`/`down`/`restart` 作用于现有栈；compose 只执行离线 `config` 渲染。现有 `btxt-foundation-*` 容器未重启（见 §6）。

## 2. 改动清单（本单）

| 文件 | 类别 | 说明 |
|---|---|---|
| `platform/docker-compose.prod.yml` | 新增 | 生产 overlay：两服务 `SPRING_PROFILES_ACTIVE=prod` + 三个 `${VAR:?msg}` 必需变量（无默认值）；不重复 mem_limit/TZ/ports |
| `platform/foundation-app-gateway/src/test/java/com/btxt/foundation/gateway/ShutdownProbeEndpoint.java` | 新增（测试类路径） | `@Profile("shutdown-probe")` 慢端点 `GET /probe/slow`（sleep 5000ms，返回 `{"status":"probe-ok"}`，前后各打一行 INFO 日志） |
| `platform/foundation-app-gateway/src/test/java/com/btxt/foundation/gateway/ShutdownProbeSecurityConfig.java` | 新增（测试类路径） | 同 profile 下独立 `securityFilterChain` 仅放行 `/probe/**`，其余仍走主链 |
| `docs/ops/RUNBOOK_20261213.md` | 修改 | §2 生产启停/自检命令与 dev/prod 语义、三个必需 env、优雅停机指引；§4 回滚/灾难重建命令同步；§7 凭据段补充 compose 层拦截 |
| `docs/evidence/2026-12-13-g0-g-prod-activation-sigterm.md` | 新增 | 本证据 |

未改：base `docker-compose.yml`、`application*.yml`、pom、主源码、STATE、锚点、PLAN、scripts、Dockerfile。探针类仅存在于 `src/test/java`，不含于生产 jar。

## 3. compose overlay 语义

```yaml
services:
  commerce-core:
    environment:
      SPRING_PROFILES_ACTIVE: prod
      BTXT_JWT_SECRET: ${BTXT_JWT_SECRET:?BTXT_JWT_SECRET is required}
      BOOKFRIEND_INTERNAL_AUTH_SECRET: ${BOOKFRIEND_INTERNAL_AUTH_SECRET:?BOOKFRIEND_INTERNAL_AUTH_SECRET is required}
  quota-gateway:
    environment:
      SPRING_PROFILES_ACTIVE: prod
      BTXT_JWT_SECRET: ${BTXT_JWT_SECRET:?BTXT_JWT_SECRET is required}
      BOOKFRIEND_INTERNAL_AUTH_SECRET: ${BOOKFRIEND_INTERNAL_AUTH_SECRET:?BOOKFRIEND_INTERNAL_AUTH_SECRET is required}
      BTXT_GATEWAY_CORS_ALLOWED_ORIGINS: ${BTXT_GATEWAY_CORS_ALLOWED_ORIGINS:?BTXT_GATEWAY_CORS_ALLOWED_ORIGINS is required}
```

叠加方式：`docker compose -f docker-compose.yml -f docker-compose.prod.yml --profile apps ...`。overlay 的 `environment` 与 base 逐键合并，覆盖 base 的 `BOOKFRIEND_INTERNAL_AUTH_SECRET: ${...:-dev-secret}` 兜底；`mem_limit`/`TZ`/`ports` 全部继承 base。

## 4. compose config 正/负控制（服务器实跑，临时树内，合成值）

### 4.1 负控制：缺 env → 非零失败（全部实际执行）

命令：`env -u BTXT_JWT_SECRET -u BOOKFRIEND_INTERNAL_AUTH_SECRET -u BTXT_GATEWAY_CORS_ALLOWED_ORIGINS docker compose -f docker-compose.yml -f docker-compose.prod.yml --profile apps config`（临时树无 `.env`，已确认 `NO_ENV_FILE`）。

```text
NEG_EXIT=1
error while interpolating services.commerce-core.environment.BOOKFRIEND_INTERNAL_AUTH_SECRET: required variable BOOKFRIEND_INTERNAL_AUTH_SECRET is missing a value: BOOKFRIEND_INTERNAL_AUTH_SECRET is required
error while interpolating services.commerce-core.environment.BTXT_JWT_SECRET: required variable BTXT_JWT_SECRET is missing a value: BTXT_JWT_SECRET is required
error while interpolating services.quota-gateway.environment.BOOKFRIEND_INTERNAL_AUTH_SECRET: ...
error while interpolating services.quota-gateway.environment.BTXT_GATEWAY_CORS_ALLOWED_ORIGINS: ...
error while interpolating services.quota-gateway.environment.BTXT_JWT_SECRET: ...
```

补充负控制（只缺网关 CORS）：`NEG2_EXIT=1`，仅报 `BTXT_GATEWAY_CORS_ALLOWED_ORIGINS ... required`。

### 4.2 正控制：三变量齐全 → 退出 0，渲染正确

合成值：`BTXT_JWT_SECRET=synth-jwt-...`、`BOOKFRIEND_INTERNAL_AUTH_SECRET=synth-internal-...`、`BTXT_GATEWAY_CORS_ALLOWED_ORIGINS=https://app.btxt.example.com,https://admin.btxt.example.com`（均非真实密钥）。

```text
POS_EXIT=0
commerce-core: SPRING_PROFILES_ACTIVE=prod, BTXT_JWT_SECRET=synth-..., BOOKFRIEND_INTERNAL_AUTH_SECRET=synth-..., TZ=Asia/Shanghai, mem_limit=939524096
quota-gateway: SPRING_PROFILES_ACTIVE=prod, BTXT_JWT_SECRET=synth-..., BOOKFRIEND_INTERNAL_AUTH_SECRET=synth-..., BTXT_GATEWAY_CORS_ALLOWED_ORIGINS=https://app.btxt.example.com,https://admin.btxt.example.com, TZ=Asia/Shanghai, mem_limit=671088640
dev-secret / dev-only 出现次数：0
```

`939524096`=896m、`671088640`=640m（Compose v5 以字节串渲染，数值与 G0-B 口径一致，overlay 未改内存）。

### 4.3 dev（base）对照：语义未变

`docker compose -f docker-compose.yml --profile apps config`（不带 overlay、unset 三变量）→ `DEV_EXIT=0`；两服务 `BOOKFRIEND_INTERNAL_AUTH_SECRET: dev-secret`，无 `SPRING_PROFILES_ACTIVE`。即默认仍是 dev，生产必须显式叠加 overlay（runbook §2 已写）。

## 5. SIGTERM 在途验证（真实 OS 信号，网关，测试类路径启动）

### 5.1 构建与启动方式（服务器容器内，全部实际执行）

```bash
# 单测（含探针类编译）：17 项全绿
docker run --rm -v $T:/src -v /root/.m2:/root/.m2 -w /src maven:3.9-eclipse-temurin-21 \
  mvn -B -ntp test -pl foundation-app-gateway -am      # BUILD SUCCESS, Tests run: 17, 12.7s
# 依赖类路径 + 一次性运行容器（无宿主端口映射）
mvn -B -ntp -q dependency:build-classpath -Dmdep.outputFile=classpath.txt -pl foundation-app-gateway
docker run -d --name g0g-run -v $T:/src -v /root/.m2:/root/.m2 -w /src/foundation-app-gateway \
  maven:3.9-eclipse-temurin-21 sleep infinity
# 启动（test classpath 在前，只有该 profile 才装配探针）
java -cp "target/test-classes:target/classes:$(cat classpath.txt)" \
  com.btxt.foundation.gateway.QuotaGatewayApplication \
  --spring.profiles.active=shutdown-probe --server.port=18081
```

`curl` 于容器内对 `127.0.0.1:18081` 发起慢请求，1s 后对 **JVM PID（33）** 执行 `kill -TERM`；未使用 `docker stop`。

### 5.2 时间线与断言（实际输出）

```text
READY after 19 polls
JAVA_PID=33
SIGTERM_SENT to 33
CURL_RC=0 JAVA_RC=143
PROBE_HTTP=200 PROBE_TIME=5.026829
PROBE_BODY={"status":"probe-ok"}
TIMELINE req_start=1797177932.659 sigterm=1797177933.679 req_done=1797177937.702 jvm_exit=1797177938.060 |
         sigterm_after_req_start=1.02s req_total=5.04s exit_after_sigterm=4.38s overall=5.40s
```

关键日志（UTC，裁剪）：

```text
16:05:32.683 INFO [io-18081-exec-4] c.b.f.gateway.ShutdownProbeEndpoint : shutdown-probe: slow request start (sleep 5000 ms)
16:05:33.686 INFO [ionShutdownHook] o.s.boot.tomcat.GracefulShutdown : Commencing graceful shutdown. Waiting for active requests to complete
16:05:37.684 INFO [io-18081-exec-4]  c.b.f.gateway.ShutdownProbeEndpoint : shutdown-probe: slow request done, responding 200
16:05:37.702 INFO [tomcat-shutdown]   o.s.boot.tomcat.GracefulShutdown : Graceful shutdown complete
```

（SIGTERM 在 `req_start+1.02s` 发出；7ms 后进入 graceful 等待；请求在其后 3.998s 内正常完成；JVM 退出码 143=128+15，`exit_after_sigterm=4.38s`。）

判定：
- 在途请求正常完成：`HTTP 200` + 预期体 `{"status":"probe-ok"}`，`curl` 返回 0。
- 进程 30s 内退出：SIGTERM 后 4.38s 退出（`wait` 返回 143），远小于 `timeout-per-shutdown-phase=30s`。
- 日志出现 graceful 迹象：`Commencing graceful shutdown. Waiting for active requests to complete` 与 `Graceful shutdown complete` 均出现（`o.s.boot.tomcat.GracefulShutdown`）。

### 5.3 探针隔离负控制

```text
MAIN_CLASSES_PROBE=0 TEST_CLASSES_PROBE=2
NO_PROFILE_PROBE_HTTP=401      # 不激活 shutdown-probe 时 /probe/slow 不装配（401 未认证），非 200
NO_PROFILE_JVM_RC=143
```

即：探针类只编译进 `target/test-classes`（`src/main` 的 `target/classes` 中 0 个），且只有 `shutdown-probe` profile 才生效；生产 profile/jar 均不包含该端点。

## 6. 清理与服务器状态

- 一次性容器 `g0g-run` 已 `docker rm -f`；`docker ps -a` 中 `g0g` 匹配数 0；`/tmp/g0g-*` 目录/渲染文件/脚本全部删除；本机临时 tar 删除。
- 端口 18081/18082 仅在一次性容器内监听（未映射宿主），容器删除后不存在；宿主端口零暴露。
- 既有栈全程未动：`btxt-foundation-{mysql,redis,kafka}-1`（Up 12h，healthy）、`btxt-foundation-commerce-core-1`（Up 10h）、`btxt-foundation-quota-gateway-1`（Up 8h）。

## 7. 偏差、未解问题与说明

1. **本机无 docker/JDK 21**：compose 正/负控制与所有 Java 构建/运行均在服务器执行（与 G0-C 同一路径）。
2. **过程偏差（已修正，如实记录）**：首次运行 JVM 报 `NoClassDefFoundError: org/springframework/boot/SpringApplication`——运行容器未挂载 `/root/.m2`，而 classpath 解析到该目录；补挂载后重跑，代码未改。
3. **SIGTERM 仅验证网关**：core 同配置同源，但 core 启动依赖 MySQL/Flyway，一次性 DB 场景不在本单时间盒内；E02 在途结论以网关真实进程为准，core 未见反向证据。
4. **运行镜像内无 `ss`（iproute2 未装）**，端口回收以“容器删除 + 宿主未映射”保证；`pgrep` 自匹配已人工排除，无残留 JVM。
5. **prod 冒烟未在本单执行**：本单验证 profile 激活渲染与守卫；真实 prod 栈冒烟属 G0 闭合验收（需真实 secret/env，不落仓库）。网关 prod CORS 必须为真实前端 origin，runbook §2/§7 已写明。
6. **overlay 禁止单独使用**：它不含 mysql/redis/kafka 定义，必须与 base 组合；runbook 已明确 dev（base）/prod（overlay）语义与自检命令。
7. 本证据全部密钥值为合成值（`synth-*`），不含任何真实凭据；SIGTERM 脚本与日志位于已删除的 `/tmp/g0g-1797177739`，验证内容已全文摘录于 §4/§5。

## 8. 编排者复核（2026-12-14，主 agent）

- 独立复跑 compose config：`env -u` 三变量 → 退出 1，报 5 处 required；合成三变量 → 退出 0，两服务 `SPRING_PROFILES_ACTIVE: prod`（2 处），`dev-secret` 命中 0；overlay 未重复 mem_limit/TZ。
- 探针边界：`src/main` 中 `probe/slow`、`shutdown-probe` 均 0 处；探针类仅在 `src/test/java` 且 `@Profile("shutdown-probe")`。
- runbook 核对：生产 base+overlay 命令、三必需 env、`config` 自检、回滚命令均已落盘。
- SIGTERM 证据核对：真实 `kill -TERM`，在途请求 5.04s 完成并返回 200；SIGTERM 后 4.38s 退出（wait=143）；日志含 `Commencing graceful shutdown` 与 `Graceful shutdown complete`。
- 残余：core 未做进程级 SIGTERM（同源配置，网关已验）；真实 prod 栈冒烟未做 → 转 G0 闭合验收（G0-H）。
