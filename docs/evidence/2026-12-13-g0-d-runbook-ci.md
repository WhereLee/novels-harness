# 2026-12-13 G0-D E12/E08 运行手册骨架 + CI 安全门禁证据

## 1. 依据与范围

- 计划：`docs/PLAN_5Y_UPGRADE_20261213.md` G0 段（runbook 骨架；CI 安全门禁 gitleaks/SCA/SBOM，E08）；§6 故障矩阵（E01）；§5 决策 8（备份/恢复、RPO≤24h/RTO≤2h、备份≤1G/月）。
- 锚点：`docs/CONFORMANCE_ANCHORS_20261213.md` E05（SAST/SCA/gitleaks/SBOM/镜像扫描）、E08（CI 分阶段含 SBOM/SAST/secret scan、分支保护、幂等部署、镜像回滚）、E12（运行手册与演练记录，G0 骨架）。
- 架构契约：`docs/ARCHITECTURE_foundation.md` §13 行 266-269（GitHub Actions `foundation.yml`：build-test/compose-smoke/contract；合并后 cross-language）与 §12（部署拓扑、端口、备份脚本、healthcheck）。
- 派单：`docs/AGENT_PLAYBOOK_5Y_20261213.md` §11 G0-D（E02/E12/E08；本单范围限定 runbook 骨架 + CI 安全门禁，E02 readiness/SIGTERM 属 G0-C 线，本文只引用不实现）。
- 环境：Windows + Git Bash；Python 3.13.7 + PyYAML 6.0.3；无 Docker；未运行 Maven；本地无 gitleaks/trivy/semgrep 可执行文件；基线 HEAD `910cb5fe6dd703c531a5cf26f5461bf585da18e1`。
- 边界：工作区同时存在 G0-C 未提交改动（prod profile/CORS/TZ 等），与本单无关，未触碰。

## 2. 交付物

| 文件 | 说明 |
|---|---|
| `docs/ops/RUNBOOK_20261213.md` | 新建：G0 骨架（启停/健康检查/回滚/备份恢复入口/水位阈值/故障矩阵入口/事件处置/证据归档/访问边界/G3 缺口） |
| `.github/workflows/foundation.yml` | 修改：push 触发面加 main；新增 secret-scan/sca-sbom/sast 三个 job；顶层最小 permissions |
| `docs/evidence/2026-12-13-g0-d-runbook-ci.md` | 本证据 |

未创建 `.gitleaks.toml`：默认规则即够用——CI 只扫增量提交范围（gitleaks-action 按 push/PR 区间扫描），仓库中既有 `btxt_dev`/`root_dev`/`dev-secret`/`change-me` 为低熵 dev 占位符且不在新增行内；若首跑命中已知 fixture 误报，再按"路径/正则最小 allowlist"补配置（见 §6 开放项）。避免先建宽 allowlist 掩盖真实泄漏。

## 3. 改动清单（foundation.yml）

`git diff --stat -- .github/workflows/foundation.yml`：1 file changed, 74 insertions(+), 1 deletion(-)。

- 触发：`push.branches` `[feat/foundation]` → `[main, feat/foundation]`；PR 与 push 的 paths 过滤全部保留，另在 PR paths 补 `.github/workflows/foundation.yml`（与 push 对齐）。
- 顶层 `permissions: contents: read`；三个新 job 各自重复 `contents: read`（无 `security-events`/`pull-requests` 写权限，因不上传 Code Scanning、不写 PR 评论）。
- 既有 `build-test`/`cross-language` 一字未动（脚本断言与 HEAD 子树相等，见 §5.2）。
- 新增 job：
  - `secret-scan`：`actions/checkout@v7`（fetch-depth 0）+ `gitleaks/gitleaks-action@v3`；`GITLEAKS_VERSION: "8.30.1"` 固定 CLI；`GITLEAKS_ENABLE_COMMENTS: "false"`（不需要 PR 写权限）。
  - `sca-sbom`：`aquasecurity/trivy-action@v0.36.0` 两次，`version: v0.70.0` 固定 Trivy 二进制；第一次 `fs` + `scanners: vuln` + `severity: HIGH,CRITICAL` + `exit-code: "1"`（高危阻断）；第二次 `format: cyclonedx` + `list-all-pkgs` 输出 `sbom-cyclonedx.json`，`actions/upload-artifact@v7` 上传（`if-no-files-found: error`）。
  - `sast`：`pip install "semgrep==1.189.0"`，`semgrep scan --config p/ci --error --metrics=off platform src`。

## 4. 选型与版本固定理由

| 环节 | 选型 | 版本固定 | 理由 |
|---|---|---|---|
| 密钥扫描 | gitleaks 官方 action | `gitleaks-action@v3` + `GITLEAKS_VERSION 8.30.1` | 契约指定官方 action、固定主版本。v3 为 Node 24 运行时（v2 的 Node 20 于 2026-09-16 起不再可用）；CLI 版本另行固定防止 action 默认版本漂移。action 级 tag `v3` 与 `v3.0.0` 均经 GitHub API 核实存在 |
| SCA + SBOM | Trivy 文件系统扫描（aquasecurity 官方 action） | `trivy-action@v0.36.0` + `version: v0.70.0` | 一个工具同时给 SCA 与 CycloneDX SBOM，覆盖 npm `package-lock.json`、Maven `pom.xml`（直接依赖）与 Python `pyproject.toml`。实地核对：该 action 的 tag 为 `v0.36.0`（无 `0.36.0` 形式，API 上 404），action 默认 Trivy 版本恰为 v0.70.0，显式写死。action 内部对 `setup-trivy`/`actions/cache` 已按 SHA 固定（action.yaml 自证），供应链面可接受 |
| SAST | Semgrep OSS（CLI，非 App） | PyPI `semgrep==1.189.0`（live PyPI 核实存在，为当前 latest） | 契约要求 OSS 固定版本、扫描 platform 与 src。不使用 `semgrep ci`/semgrep-action：它们与 Semgrep App 绑定，可能要求 `SEMGREP_APP_TOKEN`（付费/组织密钥），违反约束。`--config p/ci` 为官方 CI 规则集（免费 registry，无需 token），`--error` 使发现即失败，`--metrics=off` 关闭匿名指标 |
| 权限 | 顶层 + job 级 `contents: read` | — | 全部 job 只读仓库；不发生写回。未来若接 Code Scanning（SARIF 上传）再按最小增量加 `security-events: write` |
| 版本钉法 | 全部 `@vN`/`@vN.N.N`，无 `@main` | — | 新 job 中 `actions/*` 沿用仓库既有主版本（checkout@v7、setup-python@v6、upload-artifact@v7，与 build-test/cross-language 一致）。live API 核实：checkout/upload-artifact 当前 latest 为 v7 线，setup-python 为 v7.1.0、setup-java 为 v6.3.0（仓库既有 pin 为更保守的前一主版本，tag 均存在；升级 actions 主版本不属本单范围，未动） |

刻意未做（避免超范围/超权限）：

- 未配置 `GITLEAKS_LICENSE`：官方文档明确个人账号仓库免 license、组织账号才需要；若仓库归属组织，需用户获取免费 license 并加 repo secret（§6 开放项 1）。
- 未引入任何需要付费/组织 token 的步骤；未做 SARIF 上传与 PR 评论写回。

## 5. 本地验证（实际执行）

验证级别声明：**YAML 语法解析 + 结构化断言 + 负控制**。本地无 gitleaks/trivy/semgrep 可执行文件、无 Docker、未联网安装工具，**action 运行时行为无法本地验证**，只能静态核对输入与版本；CI 结果须 push 后确认（§6）。

### 5.1 YAML 解析与结构化断言

命令（内联 Python，PyYAML 6.0.3）：

```bash
python -  # 读取 .github/workflows/foundation.yml；处理 on->True 别名
# 断言：push branches 含 main+feat/foundation；push/PR paths 四项齐全；
#      顶层 permissions=={contents: read}；jobs 含 build-test/cross-language/secret-scan/sca-sbom/sast；
#      全部 uses 匹配 ^[^@]+@v\d+(\.\d+){0,2}$（禁 @main/@master，必须带 v 前缀版本）；
#      secret-scan 权限/ gitleaks 步骤与 GITLEAKS_VERSION；trivy 参数（HIGH,CRITICAL+exit-code 1+cyclonedx+v0.70.0）；
#      sast 安装行 semgrep==1.189.0 与扫描行 --config p/ci --error platform src
```

输出：

```text
YAML_PARSE_OK
JOBS: build-test, cross-language, secret-scan, sca-sbom, sast
STRUCT_OK: branch main+feat/foundation, paths kept, contents:read, gitleaks v3+8.30.1, trivy v0.36.0/v0.70.0, semgrep 1.189.0 p/ci
```

退出码 0。

### 5.2 既有 job 未被改动

```text
EXISTING_JOBS_IDENTICAL: True   # HEAD 的 build-test/cross-language 子树与新版逐字段相等
```

### 5.3 负控制：未固定版本必须被检出

复制 workflow 到临时目录，将 `aquasecurity/trivy-action@v0.36.0` 改为 `@main` 后跑同一校验：

```text
UNPINNED_REFS: ['aquasecurity/trivy-action@main', 'aquasecurity/trivy-action@main']
NEGCTL_EXIT=1
TMP_CLEANED=YES
```

### 5.4 runbook 脱敏与引用存在性

```text
NON_LOOPBACK_IPS: []
SECRET_ASSIGN: []
RUNBOOK_REDACTION_OK (only 127.0.0.1 loopback allowed)
REFS_EXIST_OK   # backup.sh / restore.sh / compose-infra-check.sh / compose-smoke.sh / resource_budget_check.py 均存在
```

runbook 中仅出现 `127.0.0.1` 回环地址（本地 curl/SSH 转发示例），无主机地址、账号、口令、密钥。

## 6. 未验证项与开放项

1. **CI 未运行**：所有 action 行为（gitleaks 扫描区间、Trivy DB 下载与 SBOM 产物、Semgrep registry 拉取）须 push 后由真实 run 验证；本单不得声称 CI 通过。首跑风险：p/ci 规则、Trivy HIGH/CRITICAL、gitleaks 默认规则可能在存量代码/依赖上报出既有问题，需按"先归因、后处置（修复或最小范围 allowlist/nosemgrep，禁止全局豁免）"跟进。
2. **gitleaks license 分支**：仓库若在组织账号下，`gitleaks-action@v3` 需免费 `GITLEAKS_LICENSE` repo secret（用户操作）；个人账号无需。若不接受任何 secret，可退化为"下载固定版本 gitleaks 二进制 + `gitleaks dir/git` CLI"方案（同一版本语义，无 action 许可约束）。
3. **分支保护**：E08 要求 `build-test` 等必过检查，须在 GitHub 仓库设置中启用（用户/GitHub 侧操作），本单无法验证。
4. **Java SCA 深度**：Trivy 对 `pom.xml` 只解析直接依赖，无解析后的依赖树；完整 Java SCA 计划在 P6 镜像构建阶段用 Maven CycloneDX/pom 解析补齐（不阻塞 G0）。
5. **镜像扫描**：E05 含镜像扫描，需镜像构建产物（P6 deploy job），本单仅文件系统扫描，已记录为后续约束。
6. **ARCHITECTURE §13 缺口**：契约列出的 `compose-smoke`/`contract` job 在当前 workflow 中仍不存在（仅有 build-test/cross-language），属 E08 后续补项，超出本单允许文件范围，未动。
7. **Semgrep registry 依赖**：`p/ci` 规则运行时从 semgrep.dev 拉取（免费无 token），若 registry 不可用该 job 会失败；如需完全离线，可在后续把规则 vendored 进仓库（新增文件，需另立任务）。
8. **触发面副作用**：push main 新增 run 会与 checks.yml 并行，尚未评估 CI 分钟数与并发冲突（G0 审计时确认）。

## 7. 编排者复核（2026-12-13，主 agent）

- 独立 PyYAML 解析通过：jobs = `build-test, cross-language, secret-scan, sca-sbom, sast`；顶层 `permissions: {contents: read}`；push 分支含 `main` 与 `feat/foundation`。
- 风险模式扫描：workflow 中无 `@main`、无 `pull_request_target`、无 `write-all`。
- 既有 `build-test`/`cross-language` 与 HEAD 对照未变；runbook 引用的 `backup.sh`/`restore.sh`/`compose-infra-check.sh`/`compose-smoke.sh`/`resource_budget_check.py` 均存在。
- 验收定级：静态交付通过；E08 要求的 CI 真实行为与分支保护仍为开放项——CI 须 push 后首跑（不得宣称已通过），分支保护须用户在 GitHub 设置。G0-D 记为“已交付待 CI 验证”，不计为 E2 闭合。
