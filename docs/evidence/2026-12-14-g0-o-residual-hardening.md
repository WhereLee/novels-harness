# 2026-12-14 G0-O 残余硬化：DevSecrets 共享 / CORS 回环判定 / overlay 结构化校验

- 执行窗口：2026-12-14 02:15–03:15 CST（服务器同窗口）。
- 性质：本文件是 G0-O（修复 G0-N 聚焦复验留下的 3 条低风险观察）的执行记录，**不含 G0-O 闭合结论**。
- 环境：Windows 本机仅编辑 + 打包上传（JDK 17 仅跑 `java.net` 语义矩阵）；Java 构建/测试全部在服务器执行（`ssh -i ~/.ssh/<key> root@<ecs-host>`），构建镜像 `maven:3.9-eclipse-temurin-21`（JDK 21，复用 `/root/.m2`，`--network host` + `docker.sock`）。未修改 `/root/workspace/btxt-v2`，未重启/改动现有 `btxt-foundation-*` 栈，git 只读（无 commit/push）。
- 密钥纪律：全程使用合成值（`prod-secret-*` / `synth`），未使用任何真实密钥；证据不落 token 原文。

## 0. G0-N 观察项对照

| # | G0-N 观察项 | 本单处置 | 状态 |
|---|---|---|---|
| 1 | overlay 预算门禁用行正则，`"mem_limit": 2000m`、`mem_limit : 2000m` 等 YAML 等价写法可绕过 | `scripts/resource_budget_check.py` 改为 PyYAML `yaml.compose` 结构化递归扫描（任意层级禁用键 + `<<` 合并键，带路径/行号，解析失败即 FAIL）；PyYAML 缺失时回退行扫描并警告；CI 固定安装 `pyyaml==6.0.3` | 已修复 |
| 2 | CORS 本机别名集未含 `localhost.` 与 IPv4-mapped IPv6，未覆盖 127.0.0.0/8 其他回环 | `originHost` 去末尾点；`isLocalOrigin` 对数字 host 走 `InetAddress.getByName`（`isLoopbackAddress() \|\| isAnyLocalAddress()`），普通域名不做 DNS 解析 | 已修复 |
| 3 | 占位值判定大小写敏感（`DEV-SECRET`/`DEV-ONLY-x` 可过），且同一规则在 core SecurityConfig、core InternalHmacFilter、gateway InternalSecrets 三处拷贝 | 新增 common `DevSecrets.isPlaceholder`（trim + `Locale.ROOT` 小写），三处全部收敛；gateway 保留 `prodGuardFailure()` 错误文案 | 已修复 |

## 1. 改动清单

### A. 共享 DevSecrets

- 新增 `platform/foundation-common/src/main/java/com/btxt/foundation/common/security/DevSecrets.java`：`public static boolean isPlaceholder(String)`，trim 后 `Locale.ROOT` 小写，空白 / `dev-secret` / `change-me` / `dev-only*` 前缀返回 true。
- core `config/SecurityConfig`、core `internal/InternalHmacFilter` 删除私有副本，改用 `DevSecrets.isPlaceholder`；非 prod 行为不变（`dev-secret` 仍按“已配置密钥”验签，不直通）。
- gateway `InternalSecrets.isDevPlaceholder` 委托 `DevSecrets.isPlaceholder`，`prodGuardFailure()` 的网关错误文案保留；`CoreInternalClient` / `MuxProxyHandler` 调用点不变。
- 测试：新增 common `DevSecretsTest`（19 用例，含大小写/空白/null 与“非占位值不误杀”）；core `config/ProdProfileFailFastTest`、core `internal/InternalHmacFilterProfileTest`、gateway `ProdProfileFailFastTest` 增加大写/混合大小写拒绝用例，并补非 prod 不误杀断言。

### B. CORS 回环判定

- `GatewaySecurityConfig.originHost`：host 小写、去 IPv6 方括号后去除末尾点（`localhost.` → `localhost`），剥离后为空按无效 origin。
- `GatewaySecurityConfig.isLocalOrigin`：先查别名集合；对数字 host（含 `:` 的 IPv6，或 IPv4 点分十进制字面量）调用 `InetAddress.getByName(host)`，`isLoopbackAddress() || isAnyLocalAddress()` 即本机；捕获 `UnknownHostException` 返回 false；普通域名（如 `localhost.example.com`）直接视为非本机，不做 DNS 解析。
- `GatewayCorsConfigTest`：原 19 用例全部保留；新增 `http://localhost.:5173`、`http://127.0.0.2:5173`、`http://[::ffff:127.0.0.1]:5173`、`http://[::ffff:7f00:1]:5173` prod 失败；`https://[2001:db8::1]:5173` 与 `https://localhost.example.com:5173` 通过。

### C. overlay 结构化校验

- `scripts/resource_budget_check.py`：`import yaml` 成功时用 `yaml.compose_all` + `SafeLoader` 得到带行号节点树，递归检查任意层级禁用键（`mem_limit`/`deploy`/`limits`/`resources`/`mem_reservation`/`memswap_limit`/`cpus`）与 `<<` 合并键，输出文档号/路径/行号；YAML 解析失败即 FAIL。PyYAML 不可用时回退行扫描（覆盖引号键与冒号前空格，含 `<<`），并打印“回退模式，锚点/合并键可能漏检”警告。
- `.github/workflows/docs-gates.yml`：新增 `python -m pip install pyyaml==6.0.3` 步骤；job 注释更新（anchors_gate 仅标准库；resource_budget_check 优先 PyYAML，回退行扫描）。
- 负控制：临时 overlay 的 `"mem_limit": 2000m`、`mem_limit : 2000m`、锚点 + `<<` 合并键、`deploy.resources.limits` 全部 FAIL；非 YAML 文件 FAIL；原始 overlay PASS；缺失 overlay WARN+PASS。

### D. Runbook

- `docs/ops/RUNBOOK_20261213.md` §2：JWT/内部密钥条目补充“占位值判定大小写不敏感（G0-O）”；CORS 条目补充拒绝 `localhost.`、127.0.0.0/8 其他回环与 IPv4-mapped IPv6 回环。其余未动。

## 2. 本地验证（Windows，Python 3.13.7 + PyYAML 6.0.3，JDK 17.0.10）

### 2.1 预算 gate 正/负控制（结构化路径）

```text
$ python scripts/resource_budget_check.py
BUDGET PASS
内存限额合计: 6080 MiB (上限 6144 MiB)
compose 限额: commerce-core=896m, kafka=1152m, mysql=1280m, quota-gateway=640m, redis=192m
Kafka 堆: KAFKA_HEAP_OPTS=-Xmx512m
EXIT=0

$ python scripts/resource_budget_check.py --overlay <tmp>/overlay-quoted.yml   # "mem_limit": 2000m
BUDGET FAIL: 1 项
FAIL: overlay 第 3 行（文档 1，路径 services.commerce-core.mem_limit）出现资源声明「mem_limit」（...预算只认 base）
EXIT=1

$ python scripts/resource_budget_check.py --overlay <tmp>/overlay-space.yml    # mem_limit : 2000m
FAIL: overlay 第 3 行（文档 1，路径 services.commerce-core.mem_limit）出现资源声明「mem_limit」(...)
EXIT=1

$ python scripts/resource_budget_check.py --overlay <tmp>/overlay-merge.yml    # 锚点 + << 合并键
BUDGET FAIL: 2 项
FAIL: overlay 第 2 行（文档 1，路径 x-res.mem_reservation）出现资源声明「mem_reservation」(...)
FAIL: overlay 第 5 行（文档 1，路径 services.commerce-core）使用 YAML 合并键「<<」（合并可引入被禁资源声明，预算只认 base）
EXIT=1

$ python scripts/resource_budget_check.py --overlay <tmp>/overlay-deploy.yml   # deploy.resources.limits
BUDGET FAIL: 4 项
FAIL: ... services.commerce-core.deploy / .deploy.resources / .deploy.resources.limits / .deploy.resources.limits.cpus
EXIT=1

$ python scripts/resource_budget_check.py --overlay <tmp>/overlay-invalid.yml  # services: [unclosed
FAIL: overlay ... YAML 解析失败（不得夹带非 YAML 内容）: while parsing a flow sequence
EXIT=1

$ python scripts/resource_budget_check.py --overlay <tmp>/nonexistent.yml
WARN: overlay ... 不存在，跳过 overlay 资源声明检查（非失败）
BUDGET PASS
EXIT=0
```

### 2.2 回退行扫描模式（`python -S`，屏蔽 site-packages 模拟 PyYAML 缺失）

```text
WARN: PyYAML 不可用，overlay 检查回退为行扫描（回退模式，锚点/合并键可能漏检；CI 会安装 pyyaml==6.0.3）
"mem_limit": 2000m      -> FAIL（第 3 行，引号键被覆盖）
mem_limit : 2000m       -> FAIL（第 3 行，冒号前空格被覆盖）
锚点 + << 合并键         -> FAIL 2 项（<< 行被行扫描命中）
原始 overlay             -> BUDGET PASS（EXIT=0）
```

### 2.3 两个 workflow YAML safe_load + anchors gate

```text
.github/workflows/docs-gates.yml  OK  | steps: 5（pip install pyyaml==6.0.3 + 2 gates）
.github/workflows/foundation.yml  OK  | steps: 4
$ python scripts/anchors_gate.py
total: 57 (expected 57); GATE PASS   EXIT=0
```

### 2.4 CORS 回环判定矩阵（JDK 17，复刻同款 `java.net` 代码）

```text
PASS  http://localhost.:5173            host=localhost           LOCAL
PASS  http://127.0.0.2:5173             host=127.0.0.2           LOCAL
PASS  http://[::ffff:127.0.0.1]:5173    host=::ffff:127.0.0.1    LOCAL
PASS  http://[::ffff:7f00:1]:5173       host=::ffff:7f00:1       LOCAL
PASS  https://[2001:db8::1]:5173        host=2001:db8::1         PUBLIC（仍通过）
PASS  https://localhost.example.com:5173 host=localhost.example.com PUBLIC（域名不做 DNS）
MATRIX PASS
```

说明：本机 JDK 17 无法执行 Java 21 构建，矩阵仅验证 `java.net` 解析/回环语义；权威判定为服务器 `mvn verify` 中的 `GatewayCorsConfigTest`。

## 3. 服务器验证

当前树打包至服务器 `/tmp/g0o-<ts>`（排除 `.git`/`target`/`node_modules`/`logs`/`data`；服务器 Python 3.10.12 + PyYAML 5.4.1、Docker 29.10.2）。未改动 `/root/workspace/btxt-v2` 与 `btxt-foundation-*` 栈。

### 3.1 预算 gate（服务器，正/负控制）

```text
$ python3 scripts/resource_budget_check.py
GATE_EXIT=0；BUDGET PASS

$ python3 scripts/resource_budget_check.py --overlay <tmp>/overlay-neg-quoted.yml
BUDGET FAIL: 1 项
FAIL: overlay 第 3 行（文档 1，路径 services.commerce-core.mem_limit）出现资源声明「mem_limit」(...)

$ python3 scripts/resource_budget_check.py --overlay <tmp>/overlay-neg-merge.yml
BUDGET FAIL: 2 项（锚点目标 mem_reservation + << 合并键）
```

### 3.2 全量 `mvn -B -ntp verify`（JDK 21 容器）

```bash
docker run --rm --network host \
  -v /tmp/g0o-<ts>/platform:/src -v /root/.m2:/root/.m2 \
  -v /var/run/docker.sock:/var/run/docker.sock -w /src \
  maven:3.9-eclipse-temurin-21 mvn -B -ntp verify
```

```text
BUILD SUCCESS   Total time: 03:24 min   MVN_EXIT=0
[INFO] Reactor Summary: foundation-common .. foundation-contract —— 12 模块全部 SUCCESS
       （foundation-app-core SUCCESS [02:40 min]；foundation-app-gateway SUCCESS [28.719 s]）
key tests（Failures: 0, Errors: 0；日志中非零 Failures/Errors 计数为 0）:
  common  DevSecretsTest                          Tests run: 19
  core    config.ProdProfileFailFastTest          Tests run: 21
  core    internal.InternalHmacFilterProfileTest  Tests run: 16
  core    模块合计                                 Tests run: 43
  gateway GatewayCorsConfigTest                   Tests run: 24（原 19 + 新增 5）
  gateway ProdProfileFailFastTest                 Tests run: 31
  gateway 模块合计                                 Tests run: 60
含 Testcontainers 集成用例（PurchaseFlowIT/QuotaFlashSaleFlowIT/GatewayProxyIT 等）。
临时树 `/tmp/g0o-<ts>` 与本地/服务器 tar 包已在收尾时清理。
```

## 4. 残余

- A-B3 push（远程推送/CI 真跑）未做：本单不执行 git 写操作；docs-gates 需 push 后由 CI 真跑确认（含 `pyyaml==6.0.3` 安装步骤）。
- 回退行扫描模式已知边界：锚点目标若不在 overlay 行内出现（理论上跨文档引用不可行于 YAML）可能漏检；CI 固定安装 PyYAML 走结构化路径，回退仅是本机降级手段。
- CORS 仅对数字 host 调用 `InetAddress`：普通域名（即使 DNS 解析到回环）不做解析、不判本机——与任务口径一致（避免启动期 DNS 依赖）。
