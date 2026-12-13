# 2026-12-14 G0-P gitleaks 预扫处置与复扫证据

## 1. 结论

- A-B3 推送前预扫（CI 同版本 gitleaks v8.30.1，`detect --no-git`）的 9 条 finding 分类：
  - 3 条：本地被忽略 env 文件中的真实 API key —— 本处置不读取/不打印/不删除/不提交，建议用户轮换；
  - 6 条：证据文档与 Java 测试夹具中的合成/测试值 —— 通过 `.gitleaks.toml` 白名单放行。
- 新增仓库根 `.gitleaks.toml`（gitleaks v8 语法，扩展默认规则 + 全局 allowlist）；`foundation.yml` 的 secret-scan 步骤显式指定 `GITLEAKS_CONFIG: ".gitleaks.toml"`。
- 复扫（当前树排除 `.git`/`target`/`.env`/`.env.*`，`ghcr.io/gitleaks/gitleaks:v8.30.1`）：带 `--config` 与不带 `--config`（模拟自动发现）均 `no leaks found`，FINDINGS 0 / exit 0。

## 2. 9 条 finding 分类与处置

| # | 文件 | 行 | 规则 | 分类与处置 |
|---|------|----|------|------------|
| 1 | `.env` | 2 | （A-B3 预扫报告；本次未复扫、未读取文件） | 真实 API key（值不记录）。`.gitignore` 忽略（`check-ignore`：`.gitignore:1:.env`）、`git ls-files` 为空、`git log --all` 无记录 → 不入库、不提交；建议用户轮换 |
| 2 | `.env` | 15 | 同上 | 同上 |
| 3 | `.env.deepseek.bak` | 3 | 同上 | 同上（`check-ignore`：`.gitignore:2:.env.*`） |
| 4 | `docs/evidence/2026-12-14-g0-j-lifecycle-local-profile.md` | 46 | generic-api-key | 合成值（`synthetic-*` 前缀，值不记录）→ 白名单：证据路径 + 前缀正则 |
| 5 | `docs/evidence/2026-12-14-g0-j-lifecycle-local-profile.md` | 47 | generic-api-key | 同上 |
| 6 | `platform/foundation-app-core/src/test/java/com/btxt/foundation/core/internal/PythonImportClientWireTest.java` | 15 | generic-api-key | 测试夹具（`wire-test-secret-*`，值不记录）→ 白名单：`src/test` 路径 + 前缀正则 |
| 7 | `platform/foundation-app-gateway/src/test/java/com/btxt/foundation/gateway/GatewayCorsConfigTest.java` | 13 | generic-api-key | 测试夹具（`prod-secret-*`）→ 白名单 |
| 8 | `platform/foundation-app-core/src/test/java/com/btxt/foundation/core/config/ProdProfileFailFastTest.java` | 20 | generic-api-key | 测试夹具（`dev-only-jwt-secret-change-me-*`）→ 白名单 |
| 9 | `platform/foundation-app-gateway/src/test/java/com/btxt/foundation/gateway/ProdProfileFailFastTest.java` | 21 | generic-api-key | 测试夹具（`prod-secret-*`）→ 白名单 |

说明：#4–#9 的规则/行号来自本次对照扫描（见 §5 对照 A），与 A-B3 报告一致；#1–#3 仅记录文件名/行号与只读 git 元数据，未读取文件内容。两个 env 文件均保持原样（未读取/未打印/未删除/未提交）。

## 3. `.gitleaks.toml`（仓库根，新增）

```toml
# btxt V2 gitleaks 配置（gitleaks v8.30.1，与 CI secret-scan 版本一致）
title = "btxt-v2"

[extend]
# 扩展默认规则集（v8.30.1 内置规则全部保留），而不是替换。
useDefault = true

[allowlist]
description = "只放行证据文档与测试夹具中的合成/测试密钥；.env*、src/main、application*.yml、脚本等不在此列，仍全量扫描"
paths = [
  # 证据文档：g0-j 等文档中的 docker compose 渲染命令使用 synthetic-* 合成值。
  '''docs/evidence/.*''',
  # Java 测试夹具：src/test 下的 wire/prod/dev-only/gateway 测试常量均为测试专用。
  # 注意：platform/.*/src/main/.* 不在放行范围，生产代码仍全量扫描。
  '''platform/.*/src/test/.*''',
]
regexTarget = "match"
regexes = [
  # 证据文档中的合成密钥（synthetic-... / synth-...）。
  '''synthetic-[A-Za-z0-9-]+''',
  '''synth-[A-Za-z0-9-]+''',
  # 测试夹具专用常量（与 src/test 中的实际取值前缀一致）。
  '''(?:prod|wire)-test-secret-[A-Za-z0-9-]+''',
  '''prod-secret-[A-Za-z0-9-]+''',
  '''dev-only-jwt-secret-change-me-[A-Za-z0-9-]+''',
  '''gateway-test-secret-[A-Za-z0-9-]+''',
]
```

红线（不得放行，保持全量扫描）：`.env`/`.env.*`、`src/main`、`platform/.*/src/main`、`application*.yml`、脚本与 compose 文件。配置中不含上述任何 paths 放行项。

## 4. CI 变更（仅 `foundation.yml` 的 secret-scan 步骤 env）

```yaml
      - name: gitleaks
        uses: gitleaks/gitleaks-action@v3
        env:
          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}
          GITLEAKS_VERSION: "8.30.1"
          # gitleaks-action v3 支持 GITLEAKS_CONFIG 显式指定配置；仅放行证据/测试夹具中的合成值。
          GITLEAKS_CONFIG: ".gitleaks.toml"
          GITLEAKS_ENABLE_COMMENTS: "false"
          GITLEAKS_ENABLE_SUMMARY: "true"
```

依据：gitleaks-action 官方 README（v3，查阅于 2026-12-14）明确支持 `GITLEAKS_CONFIG`（配置路径），且缺省只自动探测仓库根 `gitleaks.toml`（无点前缀），故显式指定点前缀文件名。未改动其他 job/trigger。

## 5. 复扫（服务器 `<ecs-host>`，Docker 29.10.2）

打包与传输：当前工作树排除 `.git`/`target/`/`.env`/`.env.*`（保留 `.env.example`）后上传 `/tmp/g0p-<ts>`（236MB，11925 个文件）；镜像 `ghcr.io/gitleaks/gitleaks:v8.30.1`。

| 项 | 命令要点 | 结果 |
|----|----------|------|
| 对照 A（仅默认规则，无 allowlist） | `--config=<empty.toml 仅 [extend] useDefault>` | `leaks found: 6`，EXIT=1；命中与 §2 #4–#9 逐条一致（排除 .env 后恰为 6 条合成/测试值，证明检测器有效） |
| 对照 B（负控制探针） | 同上 `--config` 换成仓库 `.gitleaks.toml`，另在仓库根放伪造 PEM 探针 | `leaks found: 1`（private-key，仅根探针）；`docs/evidence/` 内探针与 6 条已知项被路径 allowlist 抑制；`node_modules` 内探针未被读取 → allowlist 作用域正确、默认规则未失效 |
| 正式 1（显式配置） | `--config=/repo/.gitleaks.toml` | `no leaks found`，EXIT=0，报告 `[]`，扫描 ~19.47MB |
| 正式 2（模拟自动发现） | 不带 `--config`，`-w /repo`（gitleaks 配置优先级：`--config` > `GITLEAKS_CONFIG` > `GITLEAKS_CONFIG_TOML` > `(target)/.gitleaks.toml`） | `no leaks found`，EXIT=0，报告 `[]` |

```bash
docker run --rm -v /tmp/g0p-<ts>:/repo -v /tmp/g0p-out:/out -w /repo \
  ghcr.io/gitleaks/gitleaks:v8.30.1 detect --source=/repo --no-git --redact \
  --config=/repo/.gitleaks.toml --report-format=json --report-path=/out/gitleaks.json --exit-code=1
```

说明：gitleaks v8.30.1 目录扫描实测跳过 `.gitignore` 忽略的路径（node_modules、logs 内探针均未被读取；~236MB 树仅扫描 ~19.47MB）；CI 扫描 git 历史，被忽略文件本就不入库，口径一致。

清理：服务器 `/tmp/g0p-<ts>`、`/tmp/g0p-out` 与本地 tar 包均已删除（服务器 `/tmp/g0p-*` 残留计数 0）。

## 6. 残余与边界

- CI `secret-scan`（gitleaks-action@v3 + CLI 8.30.1，`fetch-depth: 0` 扫 git 历史）需 push 后真跑确认；本证据仅覆盖本地目录模式（`--no-git`，含自动发现）复扫。
- `.env`/`.env.deepseek.bak` 本地文件未动（未读取/未删除/未提交），仍被 `.gitignore` 忽略；其中真实 key 建议用户尽快轮换。
- 无 git 写操作（无 commit/push）；本任务仅新增 `.gitleaks.toml`、本证据，并修改 `foundation.yml` secret-scan 步骤 env。

## 编排者复核修正（2026-12-14）

- P 初版把合成前缀 `regexes` 放在全局 `[allowlist]`；gitleaks 的 allowlist 条件为 OR，会跨路径放行（例如 `src/main` 中的 `prod-secret-*`）。复核后**移除全部全局 regexes**，只保留两条路径放行：`docs/evidence/.*` 与 `platform/.*/src/test/.*`；`.env*`、`src/main`、`application*.yml`、脚本仍全量扫描。
- 独立负控制（`ghcr.io/gitleaks/gitleaks:v8.30.1` + `--config`，树排除 `.git`/`target`/`.env*`）：
  - `src/main` 注入 `PROD_SECRET = "prod-secret-…"` → **1 finding / exit 1**，文件命中 `LeakProbe.java`；
  - 移除探针 → **0 / exit 0**；
  - 证据/测试合成值在路径白名单内 → **0**。
- CI 仍以 `GITLEAKS_CONFIG=.gitleaks.toml` 指定配置；push 后需核对 secret-scan 首跑。
- `.env`/`.env.deepseek.bak` 为本地真实 key（gitignore、未跟踪、历史为空），未读取/未提交；建议用户自行轮换或移出仓库目录。
