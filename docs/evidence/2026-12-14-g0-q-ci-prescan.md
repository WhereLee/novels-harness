# 2026-12-14 G0-Q CI 门禁预扫（trivy fs + semgrep p/ci）

- 执行窗口：2026-12-14 02:47–03:2x CST（服务器同窗口，日志时区 UTC）。
- 性质：A-B3（push 后跑 CI）尚未获授权，本单按 `.github/workflows/foundation.yml` 的 SCA/SAST 参数在服务器预扫，提前暴露 findings。**只报告，不修 findings**；secret-scan 不在本单（见 G0-P）。全程 git 只读（无 commit/push），未重启/改动既有 `btxt-foundation-*` 栈。
- 环境：Windows 本机仅打包上传（无 docker）；扫描全部在服务器 `<ecs-host>`（`ssh -i ~/.ssh/<key> root@<ecs-host>`，Docker 29.10.2）。工具版本与 CI 一致：trivy `0.70.0`、semgrep `1.189.0`（均实测 `--version`）。
- 证据不含密钥/主机地址；未读取 `.env*`。

## 1. 结论

| 门禁 | CI 参数 | 预扫结果 | 退出码 |
|------|---------|----------|--------|
| SCA（trivy fs） | `scanners=vuln`，`severity=HIGH,CRITICAL`，`exit-code=1`，v0.70.0 | **HIGH/CRITICAL = 0**（14 个目标、184 个包全部干净） | 0 |
| SAST（semgrep） | `pip semgrep==1.189.0`，`scan --config p/ci --error --metrics=off platform src` | **findings = 0**（291 个目标，65 条规则生效） | 0 |

两个门禁各做独立负控制证明检测链路有效（见 §3.3、§4.3），因此 0 结果是"扫描有效且干净"，而非"扫描没跑"。

## 2. 扫描口径与打包

- 打包命令（CI 等价树，排除 `.git`、`target`、`.env`、`.env.*` 及 `.gitignore` 忽略项，避免本机 `node_modules`/`logs`/`data` 与 CI checkout 产生偏差）：

```bash
git ls-files -z -co --exclude-standard > /tmp/g0q-files.z
tar --null -T /tmp/g0q-files.z -czf /tmp/g0q-<ts>.tar.gz   # 785 文件，1.8MB（解包 9.4MB）
scp /tmp/g0q-<ts>.tar.gz root@<ecs-host>:/tmp/
ssh ... 'tar xzf /tmp/g0q-<ts>.tar.gz -C /tmp/g0q-<ts>'
```

- 偏差说明：任务要求仅排除 `.git`/`target`/`.env`/`.env.*`；实际额外排除了 `.gitignore` 忽略项（`web/node_modules` 等）。理由：CI 只检出 git 跟踪内容，`node_modules` 在 runner 上不存在，带上本机 `node_modules` 会让 trivy 扫到 CI 根本不存在的包。树内仅含 `.env.example`（CI 也包含），`.env`/`.env.deepseek.bak` 未打包、未读取。

## 3. Trivy（SCA，与 CI `sca-sbom` 的 scan 步骤同参）

### 3.1 镜像与漏洞库偏差

- 镜像 `ghcr.io/aquasecurity/trivy:0.70.0` 拉取成功。
- 首次运行（不指定库源）失败：trivy 默认走 `mirror.gcr.io/aquasec/trivy-db:2`，本机出口超时（`dial tcp <mirror-ip>:443: connect: connection timed out`），exit 1、未产出任何结果。按"网络不可用不得伪造结果"记录后改走 ghcr 重试。
- 重试显式指向 `TRIVY_DB_REPOSITORY=ghcr.io/aquasecurity/trivy-db:2`、`TRIVY_JAVA_DB_REPOSITORY=ghcr.io/aquasecurity/trivy-java-db:1`，DB 24s 下载成功。CI（GitHub runner）不存在该偏差，参数本身未改。

### 3.2 扫描命令与结果

```bash
docker run --rm --user 0 \
  -e TRIVY_DB_REPOSITORY=ghcr.io/aquasecurity/trivy-db:2 \
  -e TRIVY_JAVA_DB_REPOSITORY=ghcr.io/aquasecurity/trivy-java-db:1 \
  -v /tmp/g0q-<ts>:/repo:ro -v /tmp/g0q-cache:/cache -v /tmp/g0q-out:/out \
  ghcr.io/aquasecurity/trivy:0.70.0 fs --scanners vuln \
  --severity HIGH,CRITICAL --exit-code 1 --no-progress \
  --skip-dirs /repo/.git --skip-dirs /repo/target \
  --cache-dir /cache --format table -o /out/trivy-table.txt /repo
# EXIT=0

# 覆盖量核对（JSON + --list-all-pkgs，与 CI SBOM 步骤同口径）
... --format json --list-all-pkgs -o /out/trivy-full.json /repo
# EXIT=0；targets=14，pkgs_total=184，vulns_total=0
```

| 目标 | 类型 | 解析包数 | HIGH/CRITICAL |
|------|------|----------|----------------|
| platform/pom.xml | pom | 73 | 0 |
| platform/foundation-app-core/pom.xml | pom | 19 | 0 |
| platform/foundation-app-gateway/pom.xml | pom | 9 | 0 |
| platform/foundation-contract/pom.xml | pom | 9 | 0 |
| platform/foundation-flashsale/pom.xml | pom | 6 | 0 |
| platform/foundation-payment/pom.xml | pom | 6 | 0 |
| platform/foundation-quota/pom.xml | pom | 5 | 0 |
| platform/foundation-account/pom.xml | pom | 4 | 0 |
| platform/foundation-common/pom.xml | pom | 4 | 0 |
| platform/foundation-order/pom.xml | pom | 4 | 0 |
| platform/foundation-catalog/pom.xml | pom | 3 | 0 |
| platform/foundation-wallet/pom.xml | pom | 3 | 0 |
| web-next/package-lock.json | npm | 36 | 0 |
| web/package-lock.json | npm | 3 | 0 |

**HIGH/CRITICAL 计数：0（Top-20 列表为空）。**

日志中的两条口径提示（CI 同样存在，非本次偏差）：`[pom] Dependency version cannot be determined. Child dependencies will not be found.`（BOM 继承版本未解析 → 其子依赖不入扫描）；`npm` 默认抑制 dev/test 依赖。

### 3.3 负控制（证明检测链路有效）

```bash
# 临时树仅含 probe/requirements.txt（Django==2.0.0、requests==2.19.0），同参数扫描
... trivy fs --scanners vuln --severity HIGH,CRITICAL --exit-code 1 ... /repo
# EXIT=1；Total 11（HIGH: 8, CRITICAL: 3），如 CVE-2019-19844(CRITICAL, Django 2.0.0→1.11.27/2.2.9/3.0.1)
```

## 4. Semgrep（SAST，与 CI `sast` job 同参）

### 4.1 镜像偏差

- `semgrep/semgrep:1.189.0` 经镜像源拉取成功（未被白名单拦截），未回退到 `python:3.12-slim` + pip。
- 该镜像 `ENTRYPOINT=[]`，必须显式给出 `semgrep` 可执行名（初次省略报 `exec: "scan": executable file not found`，exit 127，随即修正）。

### 4.2 扫描命令与结果

```bash
docker run --rm --user 0 -e HOME=/tmp \
  -v /tmp/g0q-<ts>:/repo -w /repo semgrep/semgrep:1.189.0 \
  semgrep scan --config p/ci --error --metrics=off platform src
# EXIT=0

✅ Scan completed successfully.
 • Findings: 0 (0 blocking)
 • Rules run: 65
 • Targets scanned: 291
 • Parsed lines: ~100.0%
 • Files matching .semgrepignore patterns: 5
Ran 65 rules on 291 files: 0 findings.
```

- `p/ci` 解析到 159 条规则（python 19 / java 32 / yaml 11 / dockerfile 2 / multilang 2 等，按目标语言实际运行 65 条）。
- **finding 计数：0（规则/文件/行号 Top-20 列表为空）。**

### 4.3 负控制（证明规则集与匹配有效）

在临时副本的 `probe/` 放入已知违规探针（flask `app.run(host="0.0.0.0", debug=True)`、Java `MessageDigest.getInstance("MD5")`、compose `privileged: true`），同命令扫描 `probe`：

```text
Findings: 3 (3 blocking)；Rules run: 64；Targets scanned: 3；EXIT=1
- python.flask.security.audit.app-run-param-config.avoid_app_run_with_bad_host  probe/probe_py.py:4
- python.flask.security.audit.debug-enabled.debug-enabled                        probe/probe_py.py:4
- （第 3 条为 probe-compose.yml 的 privileged-service）
```

## 5. 网络/镜像偏差汇总与残余

| 项 | 状态 |
|----|------|
| trivy 默认 DB 源 `mirror.gcr.io` | 本机出口阻断 → 改 `ghcr.io` 库源；CI 无此问题，扫描参数未改 |
| semgrep 规则集 `p/ci` | CI 与本预扫均在运行时从 registry 解析（本次 159 条），规则集**非固定版本**，上游变更可能导致 CI 结果与本次不同 |
| trivy pom 解析 | `Dependency version cannot be determined`（BOM 继承版本未解析），CI 同口径存在相同盲区，未在上报 0 中重复计入 |
| npm dev 依赖 | trivy 默认抑制 dev/test 依赖（CI 同口径）；如需全量可加 `--include-dev-deps`（CI 未加） |
| semgrep 跳过 5 个文件 | 命中默认 `.semgrepignore` 模式（日志未列名，CI 同口径） |
| **CI 首跑** | **仍需 push 后真跑确认**（trivy-action v0.36.0 + semgrep 1.189.0 的实际 runner 行为、SBOM artifact 上传均未在本单覆盖）；本单不构成 A-B3 授权 |

## 6. 清理

- 服务器：`/tmp/g0q-<ts>`（树）、`/tmp/g0q-out`、`/tmp/g0q-cache`（1.9G 库缓存）、负控制树 `/tmp/g0q-neg`、`/tmp/g0q-trivyneg`、tar 包全部删除；临时拉取的 `ghcr.io/aquasecurity/trivy:0.70.0`、`semgrep/semgrep:1.189.0` 镜像已 `docker rmi`。
- 复核：`ls -d /tmp/g0q*` 无结果；`docker ps -a` 与 `docker images` 无 trivy/semgrep 残留；既有 `btxt-foundation-*` 五容器状态未变（Up 11–15h，未重启）。
- 本地：tar 与文件清单临时文件已删除；仓库仅新增本证据文件。
