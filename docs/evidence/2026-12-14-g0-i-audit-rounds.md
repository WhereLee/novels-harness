# G0-I 独立审计记录（Round A/B/C 三轮已收，修复中）

> 状态：三轮审计均 blocking，**不构成 G0 闭合结论**。本文件由编排者记录子代理审计结论与处置进度，用于压缩恢复；修复完成后需独立复验。

## Round A（契约盲测）— blocking

| # | Blocker | 依据 | 处置方向 |
|---|---|---|---|
| A-B1 | v2.4 限额（mysql1280/redis192/kafka1152/core896/gateway640）与冻结 ARCHITECTURE §12 表（1.5G/256M/1G/1G/512M）冲突，DECISIONS 无 ADR | ARCH §12 行 248-252；D05 变更规则；compose 行 6/26/38/69/93 | 新增 ADR V2-D07，记录修订依据（PLAN v2.4 决策 6）与新旧值；预算文档/runbook 回链 |
| A-B2 | 应用容器缺 healthcheck/restart；runbook 将其错误推到 H1 | ARCH §12 行 259；E02 阶段 G0/H1；compose 应用服务无 healthcheck/restart；gateway depends_on=service_started | G0 内补：应用 healthcheck（JRE 镜像已实测有 curl）、restart: unless-stopped、gateway depends_on service_healthy；runbook 同步 |
| A-B3 | E08 CI 安全门禁未提交/未真跑、分支保护未启用 | HEAD workflow 无 gitleaks/trivy/semgrep；G0-D 自认待 push | 需用户授权 commit/push；CI 首跑与 findings 处置后重评；分支保护由用户设置 |
| A-B4 | §10“dev 直通仅限 local profile”未实现：非 prod 非 local 空内部密钥仍可直通/无签名转发 | InternalHmacFilter:37-43；GatewayProxyController appendSignature:314-317 | 非 local 空密钥：core `/internal/**` 拒绝；gateway `/api/**` 禁止无签名转发（运行时拒绝或启动失败），local 才直通；补测试 |

## Round C（证据审计）— blocking

| # | Blocker | 依据 | 处置方向 |
|---|---|---|---|
| C-B1 | G0-H“其余 9 个库模块无测试类”口径错误 | 11 子模块中仅 core/gateway/contract 有测试；无测试库模块为 8 | 改为 8，并写明“父聚合器非库模块不计” |
| C-B2 | 真实服务器公网 IP 与 root SSH 目标出现在 G0-C/G/G-C2/H 证据 | 违反 runbook “不记录主机地址” | 全部替换为 `<ecs-host>` / `root@<ecs-host>` / `<key>`；复扫 |
| C-B3 | “应用镜像 curl 已实测”越界：只在 `-jdk` 验证，生产 Dockerfile 为 `-jre` | G0-H 行 144；runbook §3 | 已由编排者实测 `eclipse-temurin:21-jre` 含 `/usr/bin/curl`、bash、wget；补记到证据/runbook，措辞改为 JRE 实测 |
| C-B4 | 磁盘“已用约 12G”与 env-scan“3.5G(10%)”矛盾 | RESOURCE_BUDGET §2 vs env-scan | 以最新 `df -h`（12G/31%，含镜像与数据）为准；注明 env-scan 为早期口径，补测量时间 |
| C-B5 | 服务器临时树/日志已删，仅存转述，不可独立复跑 | G0-G §7.7；G0-H §6 | 补证据留存规则（脱敏日志或 sha256）；对本轮静态门禁与 `mvn verify` 复跑并归档脱敏日志/摘要 |
| C-B6 | docs/STATE.md 为未提交修改，未登记在任一 G0 证据 | git status | 在审计处置记录或证据中登记：STATE 由编排者维护，不属实现改动 |

## Round B（实现对抗）— blocking

| # | Blocker | 复现 | 处置方向 |
|---|---|---|---|
| B-B1 | `--statement` 不跑 ID 集合/阶段校验，可删行/改名/注入伪造闭合 | 全闭合副本删 V16 → `STATUS: CLOSED` exit 0；V16→V99 或注入 F99 亦 CLOSED | statement 模式强制执行 `check_sets` + `check_stages`（必要时冻结哈希）；补三类负控制 |
| B-B2 | 预算 gate 只校验 base 5 服务 | 增 `evil: mem_limit: 20000m` / `python-ai: 100m` / `deploy.limits` / 双 `-Xmx` 均 PASS | 校验 services 全集：未知服务失败、planned 若存在必须匹配、拒绝 deploy.limits、Kafka 堆必须唯一且精确 `-Xmx512m` |
| B-B3 | prod 内部 HMAC 只查 blank，公开 `dev-secret` 可通过 fail-fast | `BOOKFRIEND_INTERNAL_AUTH_SECRET=dev-secret` 启动 prod 成功 | prod 拒绝已知 dev 值（`dev-secret`/`change-me`/空/`dev-only*`）于 core/gateway 全部守卫；补测试 |
| B-OB1 | 无 `stop_grace_period`，Docker 默认 10s 会早于 30s graceful | compose 无该键 | 应用服务加 `stop_grace_period: 40s` |
| B-OB2 | CORS 仅拦 localhost/127.0.0.1/*；`0.0.0.0`、`[::1]` 未拦 | GatewaySecurityConfig 校验列表 | prod 拒绝列表补 `0.0.0.0`、`[::1]`、`::1` |
| B-OB3 | anchors/budget gate 未接入 CI | workflow 无引用 | E08 的 docs-gates job 增加两项脚本（随 push 后真跑） |

## 合并修复计划

- 代码/配置（子代理 J）：compose healthcheck/restart/stop_grace_period/depends_on、local-only 直通、prod dev-secret 拒绝、CORS 别名、runbook 同步、测试与证据。
- 门禁（子代理 K）：statement 加固、预算 gate 全集校验、docs-gates CI job、负控制与证据。
- 编排者：ADR V2-D07；证据脱敏与算术修正；磁盘口径；JRE curl 实测记录；证据留存规则；STATE 登记。
- A-B3（push/CI/分支保护）需用户授权，作为 G0 闭合外部关口。

## 处置顺序（B 收单后）

1. 合并 A/B/C blockers，去重，按“代码/配置 → 文档/证据 → 外部 push”排序。
2. 派实现子代理修 A-B2/A-B4；编排者处理 A-B1/C-B1..C-B6 文档与脱敏。
3. 复跑 gate + 受影响测试 + 审计复验（至少 A/B 复测已修项，C 复核证据）。
4. zero_blocking 后迁移锚点状态、生成完成声明；A-B3 需用户授权 push 后补 CI 证据。

## 处置进度（2026-12-14）

- A-B1：已新增 ADR `docs/DECISIONS.md` V2-D07（覆盖冻结架构 §12 资源列，旧值→新值表），`RESOURCE_BUDGET_20261213.md` §1/§3 已回链；待复验。
- C-B1：G0-H 证据已改为“其余 8 个库模块无测试类（父聚合器不计）”。
- C-B2：证据与本手册中的真实 IP/密钥名已替换为 `<ecs-host>`/`<key>`（6 文件）；待复扫。
- C-B3：JRE `eclipse-temurin:21-jre` 已实测含 `/usr/bin/curl`、`/usr/bin/bash`、`/usr/bin/wget`（curl 8.18.0），已写入 G0-H §5，作为 compose healthcheck 依据。
- C-B4：磁盘口径已写入 `RESOURCE_BUDGET_20261213.md` §2/§4：12G/31% 为镜像与数据落地后 `df -h` 口径，env-scan 3.5G/10% 为早期镜像拉取前口径。
- C-B5：证据留存规则已写入 `AGENT_PLAYBOOK_5Y_20261213.md` §5bis；本轮 gate/`mvn verify` 复跑输出由 G0-J/G0-K 证据归档。
- C-B6：`docs/STATE.md` 由编排者维护，不属实现改动；其未提交状态在本记录与 STATE 任务板登记。
- A-B2/A-B4/B-B3/B-OB1/B-OB2：G0-J 已落盘（`2026-12-14-g0-j-lifecycle-local-profile.md`）：compose healthcheck/restart/stop_grace_period/service_healthy、local-only 直通、prod dev 值拒绝、CORS 别名；服务器全量 `mvn verify` 绿（core 24+8、gateway 27+6、contract 10/1 skip）。待独立复验。
- B-B1/B-B2/B-OB3：G0-K 已落盘（`2026-12-14-g0-k-gates-hardening.md`）：statement 强制清单完整性、预算 gate 全集/planned/deploy/双 -Xmx 校验；编排者独立复跑了三类 statement 伪造与四类预算负控制，均按预期拒绝。K2 拆出独立 `.github/workflows/docs-gates.yml` 覆盖 docs/scripts 触发路径。
- A-B3：待用户授权 push；CI 首跑与分支保护是 G0 闭合的外部关口。
- 下一步：Round D 独立复验（A/B/C 已修项 + 证据/脱敏/算术），zero_blocking 后迁移锚点状态。

## Round D（独立复验）— PASS（2026-12-14）

独立复审计（只读代码 + 自建临时树 + 重跑反例）裁决：**无 blocker**；A-B1/A-B2/A-B4/B-B1/B-B2/B-B3/B-OB1/B-OB2/B-OB3/C-B1..C-B6 均在代码与复跑层面关闭。A-B3（push/CI 首跑/分支保护）仍开放，不构成“G0 已闭合”。

复跑要点：anchors GATE PASS（57，SHA `9ac7c0bc…`）；statement 删 V16/改名/注入均 exit 1，全闭合副本 CLOSED，真实清单 NOT CLOSED；预算 evil/python-ai=100m/deploy.limits/双 -Xmx/mysql=2000m/改名均 exit 1；服务器 base/prod compose render 通过（缺 prod env exit 1），5×restart、2×stop_grace 40s、4×service_healthy、两应用 curl readiness；定向 `mvn verify` BUILD SUCCESS（core 23、gateway 25、IT 3）；JRE curl 8.18.0；全仓 IP/密钥名 0 命中；证据算术/脱敏/留存规则/STATE 登记在位。

### 观察项（非 blocker，处置建议）

1. 预算 gate 只解析 base compose，docs-gates paths 未含 `platform/docker-compose.prod.yml`；当前 overlay 无资源键，未来在 overlay 增限额不会被拦。建议 H1 或推送前追加 overlay 资源声明拒绝与触发路径。
2. `GatewaySecurityConfig.isLocalOrigin` 大小写敏感且 `contains("::1")` 会误拒合法 IPv6；浏览器 Origin 规范为小写，安全风险低，属过度拦截。建议 H1 改 URI host 精确比较。
3. local profile 下 mux 无直通（1011 关闭），仅 HTTP 转发直通；fail-closed，契约未要求，接受。
4. 全部修复未提交；A-B3 待授权。
5. 网关 JWT prod 守卫拒空白/`dev-only*`，但公开值 `dev-secret`/`change-me` 仍可过（F20 既有权衡，不在 B-B3 范围）。建议 H1 与内部密钥守卫统一。

### 观察项处置（Round E 后）

- 观察 1/2/5（overlay 触发、CORS 精确匹配、JWT dev 占位值）已由 G0-M 修复：`2026-12-14-g0-m-observations-hardening.md`；Round E 聚焦复验 PASS。
- 观察 3（mux local 不直通）按契约接受。
- 观察 4 归 A-B3（push/CI/分支保护）。

## Round E（G0-M 聚焦复验）— PASS（2026-12-14）

独立复审计（只读 + 自建临时树 + 全量 `mvn verify`）裁决：**无 blocker**；G0-M 三项观察修复真实关闭，未发现新回归。复跑：anchors 57/57 PASS；budget 原始/缺失/负控制符合预期；overlay `mem_limit: 2000m` 与 `deploy/limits/cpus` 均 FAIL；服务器全量 `mvn verify` BUILD SUCCESS 3:34（core ProdProfileFailFast 17、gateway 23、CORS 19，0 失败）；prod JWT 空白/空格/`dev-secret`/`change-me`/`dev-only*` 拒绝且非 prod 不误杀；CORS `LOCALHOST`/`[::1]`/`::1`/`0.0.0.0` 拒绝、`[2001:db8::1]` 通过；docs-gates paths 含 overlay；证据无真实 IP/密钥、无越界闭合措辞。

### Round E 新增观察项（非 blocker，H1 处置）

1. overlay 行正则可被 YAML 等价写法绕过（`"mem_limit": 2000m`、`mem_limit : 2000m`）；M 证据已限定“常见行内键写法”，H1 改 YAML 解析/结构化扫描。
2. CORS 本机别名集未含 `localhost.` 与 IPv4-mapped IPv6（如 `::ffff:127.0.0.1`）；需运维主动写入，风险低，H1 用 `InetAddress` 回环判定收口。
3. 占位值判定大小写敏感，`DEV-SECRET`/`DEV-ONLY-x` 可过；同一规则在 core SecurityConfig/InternalHmacFilter 与 gateway InternalSecrets 三处拷贝，H1 统一并大小写归一。
4. A-B3 push/CI/分支保护仍未做。

### G0-O 残余硬化（2026-12-14）— 编排者独立复跑

- overlay：`"mem_limit": 2000m`、`mem_limit : 2000m`、YAML 锚点/`<<`、`deploy.limits`、非法 YAML 均 FAIL；原始 overlay PASS；docs-gates 安装 PyYAML 6.0.3。
- 占位值规则收敛到 `foundation-common` `DevSecrets`，core/gateway 不再各自拷贝；大小写变体拒绝。
- CORS 改为 `InetAddress` 回环/any-local 判定，覆盖 `localhost.`、127.0.0.0/8、IPv4-mapped IPv6。
- O 证据 `2026-12-14-g0-o-residual-hardening.md`；服务器全量 `mvn verify` BUILD SUCCESS（common 19、core 43、gateway 60，0 失败）。Round E 观察 1/2/3 关闭，mux local 按契约接受。

### A-B3 预扫（2026-12-14，未 push）

- gitleaks v8.30.1 工作树预扫 9 条：3 条为本地 `.env`/`.env.deepseek.bak` 的真实 API key（`.gitignore`、未跟踪、历史为空，不提交；建议用户轮换/移出仓库）；6 条为证据/Java 测试合成值。新增 `.gitleaks.toml` 仅按路径放行 `docs/evidence/**` 与 `platform/**/src/test/**`；复核后移除会跨路径生效的全局 regexes，并以 `src/main` `PROD_SECRET` 探针验证仍命中（1→0）。CI secret-scan 显式 `GITLEAKS_CONFIG=.gitleaks.toml`。证据 `2026-12-14-g0-p-gitleaks-prescan.md`。
- trivy fs / semgrep p/ci 预扫（G0-Q，`2026-12-14-g0-q-ci-prescan.md`）：Trivy `fs/vuln/HIGH,CRITICAL` **0**（14 目标/184 包；负控制注入 requirements 探针 11 项/exit 1）；Semgrep `p/ci` **0**（291 目标/65 规则；负控制 3 项/exit 1）。偏差：trivy 默认库源超时后改 `ghcr.io`；semgrep 镜像无 ENTRYPOINT 需显式命令；CI runner 侧仍以 action 为准。
- cross-language 预跑（G0-R，`2026-12-14-g0-r-cross-language-prescan.md`）：`python:3.12-slim` 起 `bookfriend.server:app`，`/api/health` 13s 就绪；`PythonLiveContractTest` **真跑 1/0 skip**，签名/篡改/过期断言通过，BUILD SUCCESS 11.98s；与 workflow 行 43-78 命令/env/端口一致。
- 至此 6 个 CI job 均已预验证：build-test（全量 verify）、cross-language（G0-R）、secret-scan（G0-P）、sca-sbom（Trivy 0）、sast（Semgrep 0）、docs-gates（本地复跑）。
- 交付清单 dry-run：`git add -n .gitleaks.toml .github/workflows docs scripts platform` 列出 60 路径，**不含** `.env`/`.env.*`；两个文档 gate 复跑 PASS。
- **CI 首跑（4637db6）**：foundation [49169257297](https://github.com/WhereLee/novels-harness/actions/runs/49169257297) success（5 job 全绿）、docs-gates [49169257421](https://github.com/WhereLee/novels-harness/actions/runs/49169257421) success、checks [49169257384](https://github.com/WhereLee/novels-harness/actions/runs/49169257384) success；无 findings。
- **触发面对齐（edf8e28）**：移除 foundation/docs-gates 的 `paths` 过滤，避免 docs-only/platform-only 提交缺 required check；edf8e28 的 docs-gates 已 success，foundation/checks 结果见 `2026-12-14-g0-closure.md`。
- **分支保护**：`gh api .../branches/main/protection` 返回 403（PAT 无 administration），编排者无法设置；待用户 GitHub 设置。E08 在保护完成前不写闭合。
- **锚点迁移**：F05a/F20 → 已闭合（G0-C/G/J/M/O + Round D/E）；子集声明 `--ids F05a,F20` → CLOSED；E02/E08/E14 阶段残余见闭合记录。
- 闭合记录：`2026-12-14-g0-closure.md`。

### 推送前待办（A-B3）

- 显式 `git add` 未跟踪的 scripts/锚点/预算/证据/workflow/测试/compose overlay；
- commit 后 push origin main，观察 foundation 与 docs-gates 首跑；
- 分支保护由用户在 GitHub 设置；CI findings 处置后补证据。
