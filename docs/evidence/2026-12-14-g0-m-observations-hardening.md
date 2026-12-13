# 2026-12-14 G0-M 观察项硬化：JWT prod 守卫 / CORS 精确匹配 / 预算 overlay

- 执行窗口：2026-12-14 01:30–02:30 CST（服务器同窗口）。
- 性质：本文件是 G0-M（修复 G0-L 复验留下 3 项可本地闭环观察项）的执行记录，**不含 G0-M 闭合结论**。
- 环境：Windows 本机仅编辑 + 打包上传；Java 构建/测试全部在服务器执行（`ssh -i ~/.ssh/<key> root@<ecs-host>`），构建镜像 `maven:3.9-eclipse-temurin-21`（JDK 21，复用 `/root/.m2`，`--network host` + `docker.sock`）。未修改 `/root/workspace/btxt-v2`，未重启/改动现有 `btxt-foundation-*` 栈，git 只读（无 commit/push）。
- 密钥纪律：全程使用合成值（`prod-secret-*` / `synth`），未使用任何真实密钥；证据不落 token 原文。

## 0. G0-L 观察项对照

| # | G0-L 观察项 | 本单处置 | 状态 |
|---|---|---|---|
| 1 | 网关 JWT prod 守卫只拒空白/`dev-only*`，公开值 `dev-secret`/`change-me` 仍可通过（与内部密钥守卫不一致） | core `SecurityConfig` 与 gateway `GatewaySecurityConfig` 均改为 trim 后拒绝 空白/`dev-secret`/`change-me`/`dev-only*`；网关复用 `InternalSecrets.isDevPlaceholder`，错误信息 JWT 专用 | 已修复 |
| 2 | 预算 gate 只解析 base compose，不检查 `docker-compose.prod.yml`，overlay 增资源键不会被拦 | `scripts/resource_budget_check.py` 默认同时校验 overlay（资源声明键即 FAIL 并给行号，缺失仅 WARN）；`docs-gates.yml` 触发路径加入 overlay | 已修复 |
| 3 | CORS `isLocalOrigin` 大小写敏感且 `contains("::1")` 误拒合法 IPv6；`http://::1:5173` 依赖子串拦截 | 改为 URI host 精确比较（大小写不敏感，IPv6 去方括号）；无效 origin 与本机地址错误信息分离 | 已修复 |

## 1. 改动清单

### A. JWT prod 守卫（core + gateway）

- `platform/foundation-app-core/src/main/java/com/btxt/foundation/core/config/SecurityConfig.java`：prod 下 `isDevPlaceholder`（trim 后空白 / `dev-secret` / `change-me` / `dev-only*` 前缀）抛 `IllegalStateException`，信息含 `BTXT_JWT_SECRET` 与占位值清单；非 prod 不拦。
- `platform/foundation-app-gateway/src/main/java/com/btxt/foundation/gateway/GatewaySecurityConfig.java`：prod 下复用同包 `InternalSecrets.isDevPlaceholder(secret)`，JWT 专用错误信息（同样含 `BTXT_JWT_SECRET` 与 `dev-secret/change-me/dev-only*`）。
- 测试：core `config/ProdProfileFailFastTest`、gateway `ProdProfileFailFastTest` 各新增参数化拒绝用例（`dev-secret`、`change-me`、空格/空白、`dev-only*`、trim 变体）、null 拒绝、强密钥通过、非 prod 公开值不拦；原有用例全部保留。

### B. CORS 精确匹配

- `GatewaySecurityConfig.isLocalOrigin`：`java.net.URI` 解析后按 host 精确比较（小写、IPv6 去方括号），别名集 `localhost`、`127.0.0.1`、`0.0.0.0`、`::1`、`0:0:0:0:0:0:0:1`；`*` 仍由调用方单独拒绝。
- prod 校验顺序：`*` → 无效 origin（无 scheme/host，含 `http://::1:5173`）→ 本机地址；两类错误信息分别为「本机通配地址」与「无效 origin」。
- `GatewayCorsConfigTest`：保留原 9 用例语义，新增合法 IPv6 `https://[2001:db8::1]:5173` 通过，`http://LOCALHOST:5173`、`http://localhost:5173`、`http://127.0.0.1:5173`、`http://0.0.0.0:5173`、`http://[::1]:5173`、`http://[0:0:0:0:0:0:0:1]:5173`、`http://::1:5173` 失败，以及错误信息区分断言。

### C. 预算 overlay

- `scripts/resource_budget_check.py`：新增 `check_overlay`，默认读取 `<root>/platform/docker-compose.prod.yml`（`--overlay` 可覆盖）；常见行内键写法（含引号键、冒号前空格）出现 `mem_limit`/`deploy`/`limits`/`resources`/`mem_reservation`/`memswap_limit`/`cpus` 即 FAIL 并给行号；overlay 缺失仅打印 WARN；`BUDGET PASS` 输出保持。**已知边界（G0-N 观察）**：行正则无法覆盖 YAML 锚点/合并键等非行内等价写法，H1 改为 YAML 解析或结构化键扫描。
- `.github/workflows/docs-gates.yml`：push/pull_request paths 均加入 `platform/docker-compose.prod.yml`。

### D. Runbook

- `docs/ops/RUNBOOK_20261213.md` §2 `BTXT_JWT_SECRET` 条目补充 prod 守卫同拒空白与公开 dev 占位值；§3 新增「启动即失败形态」（JWT/内部密钥占位值 fail-fast 的诊断口径）。其余未动。

## 2. 本地验证

### 2.1 docs-gates 正/负控制（Windows 本机，Python 3.13）

```text
$ python scripts/resource_budget_check.py
BUDGET PASS
内存限额合计: 6080 MiB (上限 6144 MiB)
compose 限额: commerce-core=896m, kafka=1152m, mysql=1280m, quota-gateway=640m, redis=192m
Kafka 堆: KAFKA_HEAP_OPTS=-Xmx512m
EXIT=0

$ python scripts/resource_budget_check.py --overlay <temp>/overlay-neg.yml   # commerce-core 下注入 mem_limit: 2000m
BUDGET FAIL: 1 项
FAIL: overlay 第 12 行出现资源声明「mem_limit: 2000m」（... 预算只认 base）
EXIT=1

$ python scripts/resource_budget_check.py --overlay <temp>/nonexistent.yml
WARN: overlay ... 不存在，跳过 overlay 资源声明检查（非失败）
BUDGET PASS
EXIT=0

$ python scripts/anchors_gate.py
total: 57 (expected 57); GATE PASS
EXIT=0

$ python scripts/anchors_gate.py --anchors <temp>/anchors-neg.md   # 临时副本删除 F05a 行
FAIL: 缺失 ID (1): F05a
FAIL: 锚点总数不符: 实际 56, 期望 57
GATE FAIL (2 errors)
EXIT=1
```

### 2.2 YAML safe_load（docs-gates.yml）

`yaml.safe_load` 通过；push/pull_request paths 均含 `platform/docker-compose.prod.yml`。

### 2.3 CORS host 匹配矩阵（Java URI 语义复刻，JDK 17 运行时）

```text
ACCEPT  https://app.btxt.example.com => PASS
ACCEPT  https://[2001:db8::1]:5173 => PASS
LOCAL   http://LOCALHOST:5173 / http://localhost:5173 / http://127.0.0.1:5173 /
        http://0.0.0.0:5173 / http://[::1]:5173 / http://[0:0:0:0:0:0:0:1]:5173 => PASS（全部拒绝）
INVALID http://::1:5173（host=null）=> PASS（按无效 origin 拒绝）
MATRIX PASS
```

说明：本机 JDK 17 无法执行 Java 21 构建，本矩阵仅验证 URI 解析语义；权威判定为服务器 `mvn verify` 中的 `GatewayCorsConfigTest`。

## 3. 服务器验证

当前树打包至服务器 `/tmp/g0m-1797184772`（排除 `.git`/`target`/`node_modules`/`logs`/`data`；服务器 Python 3.10.12、Docker 29.10.2）。未改动 `/root/workspace/btxt-v2` 与 `btxt-foundation-*` 栈。

### 3.1 预算 gate（服务器，正/负控制）

```text
$ python3 scripts/resource_budget_check.py        # 原始 overlay
BUDGET_EXIT=0（BUDGET PASS，输出与本地一致）

$ python3 scripts/resource_budget_check.py --overlay .../overlay-neg.yml   # commerce-core 下注入 mem_limit: 2000m
BUDGET_NEG_EXIT=1
BUDGET FAIL: 1 项
FAIL: overlay 第 12 行出现资源声明「mem_limit: 2000m」（mem_limit/deploy/limits/resources/mem_reservation/memswap_limit/cpus 不得写入 docker-compose.prod.yml，预算只认 base）
```

说明：anchors gate 的冻结哈希校验依赖 git HEAD blob，tar 包不含 `.git` 时服务器不可跑；本地仓库已 PASS（§2.1），CI 以完整 checkout 运行。

### 3.2 全量 `mvn -B -ntp verify`（JDK 21 容器）

```bash
docker run --rm --network host \
  -v /tmp/g0m-1797184772/platform:/src -v /root/.m2:/root/.m2 \
  -v /var/run/docker.sock:/var/run/docker.sock -w /src \
  maven:3.9-eclipse-temurin-21 mvn -B -ntp verify
```

```text
VERIFY_EXIT=0
[INFO] foundation-app-core ................................ SUCCESS [02:54 min]
[INFO] foundation-app-gateway ............................. SUCCESS [ 29.537 s]
[INFO] BUILD SUCCESS
[INFO] Total time:  03:37 min   (Finished at 2026-12-13T18:03:45Z)
```

关键测试（全部 Failures: 0, Errors: 0）：

```text
core    config.ProdProfileFailFastTest      Tests run: 17  (原 7 + 新增 10)
gateway ProdProfileFailFastTest             Tests run: 23  (原 13 + 新增 10)
gateway GatewayCorsConfigTest               Tests run: 19  (原 9 + 新增 10)
gateway 模块合计                              Tests run: 47
```

含 Testcontainers 集成用例（PurchaseFlowIT/QuotaFlashSaleFlowIT/GatewayProxyIT 等）。临时树 `/tmp/g0m-1797184772` 与本地 tar 包已在收尾时清理。

## 4. 残余

- mux `local` profile 无签名直通：按契约 §10（dev 本地直通仅限 local profile）接受，不在本单改动范围。
- A-B3 push（远程推送/CI 真跑）未做：本单不执行 git 写操作；docs-gates 需 push 后由 CI 真跑确认。
