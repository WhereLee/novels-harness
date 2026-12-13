# 2026-12-14 G0-J 生命周期与 local-only 直通修复证据（compose healthcheck/restart/stop_grace_period、内部密钥 local 语义、prod dev 值拒绝、CORS 别名）

- 执行窗口：2026-12-14 01:15–01:50 CST（服务器日志 UTC `2026-12-13T17:15–17:50Z`，同一时间）。
- 性质：本文件是 G0-J 修复（审计 A-B2 / A-B4 / B-B3 / B-OB1 / B-OB2）的执行记录，**不含闭合结论**；复验与闭合裁决属独立审计。
- 环境：Windows 本机仅编辑 + 文本校验（JDK 17，无 docker，未联网装依赖）；Java 21 构建/测试在服务器执行（`ssh -i ~/.ssh/<key> root@<ecs-host>`），构建镜像 `maven:3.9-eclipse-temurin-21`（复用 `/root/.m2`；Testcontainers 用挂载 `/var/run/docker.sock` + `--network host`）。仅使用 `/tmp/g0j-1797182545` 临时树与一次性容器；未修改 `/root/workspace/btxt-v2`，未重启/变更既有 `btxt-foundation-*` 栈，git 只读（无 commit/push）。
- 密钥纪律：全程合成值（`synthetic-*`、测试内 `*-test-secret-*`）；`dev-secret` 仅作为仓库内公开 dev 占位值出现；无真实凭据、无真实主机地址（统一 `<ecs-host>`）。

## 0. 契约与审计依据

- 契约 §10 行 230（`docs/ARCHITECTURE_foundation.md`）：**生产 profile 下 `BOOKFRIEND_INTERNAL_AUTH_SECRET` 缺失即启动失败**，禁止直通；网关未配置密钥不得调用 Python（**dev 本地直通仅限 `local` profile**）。
- 契约 §12 行 259：**各服务 healthcheck；`depends_on: condition: service_healthy`；quota-gateway 最后启动。**
- 锚点 E02（`docs/CONFORMANCE_ANCHORS_20261213.md` 行 74）：健康与生命周期：readiness 依赖清单=MySQL/Redis；优雅停机；restart/限额/healthcheck。
- 审计记录 `docs/evidence/2026-12-14-g0-i-audit-rounds.md`：
  - A-B2：应用容器缺 healthcheck/restart；gateway `depends_on=service_started`；runbook 将 healthcheck/restart 错误推迟到 H1。
  - A-B4：非 prod 非 local 且内部密钥为空时，core `/internal/**` 仍放行、gateway `/api/**` 仍无签名转发 Python。
  - B-B3：prod 内部 HMAC 守卫只查 blank，公开 `dev-secret` 可通过 fail-fast。
  - B-OB1：无 `stop_grace_period`，Docker 默认 10s 停顿会早于 30s graceful 上限。
  - B-OB2：prod CORS 未拦 `0.0.0.0`、`[::1]`、`::1`。

## 1. 改动清单

| 文件 | 类别 | 说明 |
|---|---|---|
| `platform/docker-compose.yml` | 修改 | mysql/redis/kafka/commerce-core/quota-gateway 全部 `restart: unless-stopped`；两应用容器新增 readiness healthcheck（core `:8081`、gateway `:8080`；interval 10s / timeout 5s / retries 6；start_period core 60s、gateway 40s）；commerce-core/quota-gateway 新增 `stop_grace_period: 40s`；`quota-gateway.depends_on.commerce-core.condition: service_healthy` |
| `platform/foundation-app-core/.../internal/InternalHmacFilter.java` | 修改 | 未配置密钥时：`local` profile 才直通；其余 profile（含默认/dev/staging）`/internal/**` 一律 401（fail-closed，错误体含 local 语义）；prod 守卫从“仅 blank”扩为空白/`dev-secret`/`change-me`/`dev-only*` |
| `platform/foundation-app-gateway/.../GatewayProxyController.java` | 修改 | 注入 `Environment`；内部密钥为空且非 `local` 时，所有 Python 转发入口（普通 HTTP/编码路径/books、session create/delete、legacy）统一 503 统一错误体，`/commerce/**` 与 `/api/auth/**` 不受影响 |
| `platform/foundation-app-gateway/.../InternalSecrets.java` | 新增 | 网关侧统一 dev 占位值判定（空白/`dev-secret`/`change-me`/`dev-only*`）与 prod 守卫异常文案 |
| `platform/foundation-app-gateway/.../CoreInternalClient.java` | 修改 | prod 守卫改用 `InternalSecrets.isDevPlaceholder`（拒绝公开 dev 值） |
| `platform/foundation-app-gateway/.../MuxProxyHandler.java` | 修改 | 同上（mux 上游签名密钥守卫） |
| `platform/foundation-app-gateway/.../GatewaySecurityConfig.java` | 修改 | prod CORS 拒绝列表补 `0.0.0.0`、`[::1]`、`::1`（与既有 localhost/127.0.0.1/* 合并为 `isLocalOrigin`） |
| `platform/foundation-app-core/src/test/java/.../internal/InternalHmacFilterProfileTest.java` | 新增 | 11 用例：local 直通、默认/dev/staging 401、非 internal 路径不受影响、dev 值非 prod 仍验签、prod 五类占位值失败、prod 强密钥通过 |
| `platform/foundation-app-gateway/src/test/java/.../GatewayCorsConfigTest.java` | 修改 | +3 用例：prod 拒绝 `0.0.0.0`、`[::1]`、`::1`；prod 非别名 origins 通过 |
| `platform/foundation-app-gateway/src/test/java/.../ProdProfileFailFastTest.java` | 修改 | +6 用例：`CoreInternalClient` 对 4 类占位值 prod 失败、MuxProxyHandler 对 `dev-secret` prod 失败、非 prod 公开 dev 值不拦 |
| `platform/foundation-app-gateway/src/test/java/.../GatewayPythonForwardBlockedIT.java` | 新增 | 2 用例：非 local + 空密钥时 6 条 Python 转发路径均 503 且 Python 零命中；`/commerce/**`、`/api/auth/**` 正常 |
| `platform/foundation-app-gateway/src/test/java/.../GatewayLocalDirectPassIT.java` | 新增 | 1 用例：`local` profile + 空密钥时 `/api/**` 无签名直通（上游确认无签名/无上下文头） |
| `docs/ops/RUNBOOK_20261213.md` | 修改 | 删除“healthcheck/restart 推迟到 H1”表述（改记 G0-J 已落地）；补 stop_grace_period、readiness healthcheck、local profile dev 语义（compose dev 用 dev-secret）、prod dev 值拒绝、CORS 别名；probe 注释改为 JRE 实测 |
| `docs/evidence/2026-12-14-g0-j-lifecycle-local-profile.md` | 新增 | 本证据 |

未改：`application*.yml`（local profile 通过 `SPRING_PROFILES_ACTIVE=local` 激活，无需新配置文件）、`platform/Dockerfile`、`platform/docker-compose.prod.yml`、`scripts/`、`.github/`、STATE、锚点、PLAN、DECISIONS、其他模块源码。

## 2. compose 渲染（服务器 `docker compose config`，退出 0）

```bash
cd /tmp/g0j-1797182545/platform
docker compose -f docker-compose.yml --profile apps config > base-config.yml          # BASE_EXIT=0
BTXT_JWT_SECRET=synthetic-jwt-secret-for-render-0123456789 \
BOOKFRIEND_INTERNAL_AUTH_SECRET=synthetic-internal-secret-for-render-0123456789 \
BTXT_GATEWAY_CORS_ALLOWED_ORIGINS=https://app.example.test \
docker compose -f docker-compose.yml -f docker-compose.prod.yml --profile apps config > prod-config.yml   # PROD_EXIT=0
```

base 渲染（quota-gateway 节选；commerce-core 同构）：

```yaml
  quota-gateway:
    restart: unless-stopped
    stop_grace_period: 40s
    depends_on:
      commerce-core:
        condition: service_healthy
        required: true
    healthcheck:
      test:
        - CMD-SHELL
        - curl -fsS http://127.0.0.1:8080/actuator/health/readiness
      timeout: 5s
      interval: 10s
      retries: 6
      start_period: 40s
```

```yaml
  commerce-core:
    restart: unless-stopped
    stop_grace_period: 40s
    healthcheck:
      test: [CMD-SHELL, curl -fsS http://127.0.0.1:8081/actuator/health/readiness]
      timeout: 5s
      interval: 10s
      retries: 6
      start_period: 1m0s
```

- 5 个服务 `restart: unless-stopped` 渲染计数 5/5；两应用 `stop_grace_period: 40s`；4 个 `condition: service_healthy`（core 的 mysql/redis/kafka + gateway 的 core）。
- prod overlay 渲染中 core/gateway 均为 `SPRING_PROFILES_ACTIVE: prod`、`stop_grace_period: 40s`，`depends_on` 仍为 `service_healthy`。
- 资源预算 gate 本地复跑 `python scripts/resource_budget_check.py` → `BUDGET PASS`（限额合计 6080 MiB，未受本单改动影响）。

### 2.1 真实容器探针命令核实（只读，未重启存量栈）

```bash
docker exec btxt-foundation-commerce-core-1 sh -c 'command -v curl; curl -fsS -o /dev/null -w ... http://127.0.0.1:8081/actuator/health/readiness'
docker exec btxt-foundation-quota-gateway-1 sh -c 'command -v curl; curl -fsS -o /dev/null -w ... http://127.0.0.1:8080/actuator/health/readiness'
```

输出：两容器均 `/usr/bin/curl`，`core_readiness=200`、`gateway_readiness=200`（镜像基于 `eclipse-temurin:21-jre`，与 healthcheck 命令一致）。

## 3. 行为语义（core）

| 场景 | profile | `btxt.internal.secret` | `/internal/**` 结果 | 覆盖测试 |
|---|---|---|---|---|
| 本地直通 | `local` | 空 | 放行（不消费 body） | `InternalHmacFilterProfileTest#localProfileWithBlankSecretPassesThrough` |
| 默认裸跑 | 无 | 空 | 401 UNAUTHORIZED（detail 含 local profile 语义） | `#defaultProfileWithBlankSecretRejectsInternal` |
| 非 local 非 prod | `dev`/`staging` | 空 | 401 | `#nonProdNonLocalProfileWithBlankSecretRejectsInternal` |
| 非 internal 路径 | 无 | 空 | 不受影响（`shouldNotFilter`） | `#blankSecretDoesNotBlockNonInternalPaths` |
| dev 占位值（非 prod） | `dev` | `dev-secret` | 仍强制验签（未签名 401），不直通 | `#devPlaceholderSecretKeepsEnforcementOutsideProd` |
| prod 占位值 | `prod` | 空/空白/`dev-secret`/`change-me`/`dev-only*` | 启动失败 `IllegalStateException`（消息含 `BOOKFRIEND_INTERNAL_AUTH_SECRET` 与占位值清单） | `#prodRejectsKnownDevPlaceholders`（5 invocation） |
| prod 强密钥 | `prod` | 64 字符合成值 | 启动通过 | `#prodAcceptsStrongSecret` |

## 4. 行为语义（gateway）

| 场景 | profile / 密钥 | 结果 | 覆盖测试 |
|---|---|---|---|
| 非 local + 空密钥 | 默认 profile，`btxt.gateway.context-secret=""` | `GET /api/harness/ping`、`/api/harness/sessions/s1/events`、`/api/sessions/s1/journal`、`/api/books/7/pages`、`POST /api/harness/books/7/sessions`（create）、`DELETE /api/harness/sessions/new1`（delete）全部 503 `{"code":"UNAVAILABLE",...}`；Python stub 命中数不变（零转发） | `GatewayPythonForwardBlockedIT#pythonForwardsAreBlockedWith503AndUnifiedErrorBody` |
| 非 local + 空密钥（不受影响面） | 同上 | `/commerce/orders` 200（Idempotency-Key 原样）、`/api/auth/login` 200（匿名） | `#commerceAndAnonymousAuthAreNotBlocked` |
| local + 空密钥 | `local`，空 | `GET /api/harness/ping` 200；上游确认无 `X-Bookfriend-Signature`、无 `X-Btxt-Context`（dev 直通不伪造签名） | `GatewayLocalDirectPassIT` |
| prod 占位值 | `prod` | `CoreInternalClient` 对 `dev-secret`/`change-me`/`dev-only*`/空白启动失败；`MuxProxyHandler` 对 `dev-secret` 启动失败；非 prod 不拦 | `ProdProfileFailFastTest`（6 新用例） |
| prod CORS 别名 | `prod` | `http://0.0.0.0:5173`、`http://[::1]:5173`、`http://::1:5173` 均启动失败；非别名 origins 通过 | `GatewayCorsConfigTest`（3 新用例） |

负控制要点：Blocked IT 的 Python stub 对 `/api/` 前缀计数，断言 503 前后命中数相等——若守卫失效（回退为无签名转发），计数会增加且断言失败；Local IT 的上游断言“无签名”确保直通不会被误判为签名成功。

## 5. 服务器全量测试（最终树）

```bash
docker run --rm --network host \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v /tmp/g0j-1797182545/platform:/src -v /root/.m2:/root/.m2 -w /src \
  maven:3.9-eclipse-temurin-21 mvn -B -ntp verify
```

- 源码一致性：执行前用 md5 对比本机工作区与 `/tmp/g0j-1797182545/platform`，本单改动的 12 个代码/配置/测试文件（compose 1、core 主代码 1、core 测试 1、gateway 主代码 5、gateway 测试 4）全部一致。
- 结果：**BUILD SUCCESS**（`MVN_EXIT=0`，`Total time: 03:30 min`），reactor **12/12 SUCCESS**（core 02:52 / gateway 27.240s / contract 6.537s）。

```text
[INFO] Tests run: 24, Failures: 0, Errors: 0, Skipped: 0     # core 单测（含 InternalHmacFilterProfileTest 11）
[INFO] Tests run: 8, Failures: 0, Errors: 0, Skipped: 0      # core IT（Account/Catalog/InternalContract/MyBatis/Purchase/QuotaFlashSale×2/Recon）
[INFO] Tests run: 27, Failures: 0, Errors: 0, Skipped: 0     # gateway 单测（Cors 9 / ProdFailFast 13 / yml 3 / WsTicket 2）
[INFO] Tests run: 6, Failures: 0, Errors: 0, Skipped: 0      # gateway IT（GatewayProxyIT 3 / PythonForwardBlocked 2 / LocalDirectPass 1）
[INFO] Tests run: 10, Failures: 0, Errors: 0, Skipped: 1     # contract（PythonLiveContractTest 无真实 Python 环境变量，按既有策略跳过）
[INFO] BUILD SUCCESS
```

- 迭代记录（透明）：首轮全量失败于 gateway **测试编译**——新 IT 把 `HttpRequest.Builder.GET()/DELETE()` 的返回值（Builder）当作 HttpRequest；core 模块两轮均 SUCCESS。修正测试代码后，独立 gateway 定向 `mvn verify -pl foundation-app-gateway -am`（BUILD SUCCESS，单测 27 + IT 6）与上述最终全量 run3 均全绿。run1/run2 的失败仅为测试代码编译错误，不涉及主代码/配置。

## 6. 未解问题与偏差

- **行为收紧（有意，契约 §10）**：非 local 非 prod 且内部密钥为空的裸 dev 进程，core `/internal/**` 由“直通”改为 401、网关 Python 转发由“无签名转发”改为 503；本地开发需激活 `SPRING_PROFILES_ACTIVE=local` 或设置密钥（compose dev 默认 `dev-secret`）。
- **local 直通的覆盖边界**：local 空密钥下仅无需 core 归属前置的 `/api/**` 可直通；`/api/harness/books/{id}/sessions`、`/api/harness/sessions/**`、`/api/sessions/**`、`/api/books/{id}/**` 仍需调用 core 内部归属接口，`CoreInternalClient` 空密钥直接 503（无签名能力）。未为该组合新增无签名归属通道（无契约要求）。
- **mux WS 不提供 local 直通**：`MuxProxyHandler` 在密钥为空时对所有 profile 以 1011 关闭（沿既有实现，契约未要求 local WS 直通）。
- **compose up 实测未做**：受“禁止重启现有栈”约束，本轮以 `docker compose config` 渲染 + 真实容器内 readiness/curl 核实替代；healthcheck 达 healthy 的实际时长与 `stop_grace_period` 在 SIGTERM 下的容器级表现，需在下次部署窗口 `up -d` 后观察（登记为残余验证项，不宣称已验证）。
- **unhealthy 不自动重启**：Docker restart 策略不因 healthcheck 转 unhealthy 自动重启；runbook §3 已写明按 §6 排查依赖。
- **healthcheck 依赖 JRE 内 curl**：已实测 `eclipse-temurin:21-jre` 含 `/usr/bin/curl`；换精简镜像需同步替换探针命令（runbook §3 已注明）。
- 本单未改 `application*.yml`：`local` 是 Spring 内置可激活 profile 名，无需注册文件；未新增 `application-local.yml`。

## 7. 脱敏声明

- 证据内主机一律 `<ecs-host>`/`<key>`；compose 渲染中的 `dev-secret` 为仓库内公开 dev 默认值，其余密钥均为 `synthetic-*`/测试常量；无真实 token、签名原文与生产凭据。

## 8. 编排者独立复跑（2026-12-14，不属于本单实现）

- 将当前工作区 `platform/`（排除 target）打包到服务器 `/tmp/g0l-<ts>`，用 `maven:3.9-eclipse-temurin-21` + `docker.sock` + `--network host` 独立执行 `mvn -B -ntp verify`：**BUILD SUCCESS**，`MVN_EXIT=0`；core 单测 24 / IT 8、gateway 单测 27 / IT 6、contract 10（跳过 1），与 §5 计数一致；临时树与 tar 已清理（`TMP_CLEAN`）。
- 复跑两个文档门禁：`anchors_gate.py` → `GATE PASS`（57/57，冻结哈希 `9ac7c0bc…`）；`resource_budget_check.py` → `BUDGET PASS`（6080/6144 MiB，5 服务限额与 Kafka `-Xmx512m` 均匹配）。
- 代码核对：`GatewayProxyController` 的 503 守卫在所有 `/api/**` Python 路由之前执行（普通/编码/books/session create/delete/legacy 共用同一入口）；`CoreInternalClient` 与 `MuxProxyHandler` 均为 `@Component`，prod 守卫在启动期执行；local IT 断言上游无 `X-Bookfriend-Signature`/`X-Btxt-Context`。
