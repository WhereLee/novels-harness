# .github/workflows/foundation.yml

- sha256: efb9bd8090c2ae325f5beac4796131ae4962c602e5852aa30e701d50a6d33df2
- category: config
- loc: 138
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

`foundation` 工作流：在 `main`/`feat/foundation` 的 push 与全部 PR 上执行 Java 平台构建测试、Java 对 Python 的实时契约、密钥扫描、Trivy SCA+SBOM 与 Semgrep SAST 五个 job；L8 注释确定全 workflow 只读仓库，扫描结论以日志/artifact 呈现，不写 PR、不上传 Code Scanning。

## 关键实现

- 触发与权限（L3-L10）：`push.branches: [main, feat/foundation]`、`pull_request`；`permissions.contents: read`。
- build-test（L13-L31）：`working-directory: platform`，temurin 21 + maven 缓存（L20-L24），入口 `mvn -B -ntp verify`（L25），`if: always()` 上传 `platform/**/target/surefire-reports/**` 为 `surefire-reports`，缺失不失败（L26-L31）。
- cross-language（L33-L68）：Python 3.12 安装 fastapi/uvicorn/python-multipart 后，以 `PYTHONPATH=src` 启动 `bookfriend.server:app` 于 127.0.0.1:8199 并注入 `BOOKFRIEND_INTERNAL_AUTH_SECRET`（L41-L45）；最多 60 次、每次 1 秒轮询 `/api/health`，超时打印日志并失败（L46-L54）；随后 Java 侧以 `BTXT_PYTHON_BASE_URL=http://127.0.0.1:8199` 执行 `mvn -B -ntp -pl foundation-contract -am test -Dtest=PythonLiveContractTest -Dsurefire.failIfNoSpecifiedTests=false`（L60-L68）。
- secret-scan（L71-L88）：`gitleaks/gitleaks-action@v3`、`fetch-depth: 0`、`GITLEAKS_VERSION=8.30.1`、`GITLEAKS_CONFIG=.gitleaks.toml`，关闭评论、开启摘要。
- sca-sbom（L91-L122）：`aquasecurity/trivy-action@v0.36.0` 以 trivy `v0.70.0` 扫文件系统，`scanners: vuln`、`severity: HIGH,CRITICAL`、`exit-code: "1"` 阻断（L98-L106）；同 action 输出 cyclonedx SBOM 到 `sbom-cyclonedx.json`（L107-L116），上传失败即 job 失败（L122）。
- sast（L125-L138）：`pip install "semgrep==1.189.0"` 后执行 `semgrep scan --config p/ci --error --metrics=off platform src`。

## 依赖与契约

- 依赖仓库布局：`platform/` Maven 聚合根、`src/bookfriend/server.py` 的 `GET /api/health`（该文件 L404）、模块 `foundation-contract` 的 `PythonLiveContractTest`。
- 契约测试用 `@EnabledIfEnvironmentVariable(named = "BTXT_PYTHON_BASE_URL", ...)` 门控，env 缺失时用例被跳过，`-Dsurefire.failIfNoSpecifiedTests=false` 保证无指定用例也不失败。
- `.gitleaks.toml` 由 `GITLEAKS_CONFIG` 注入，其头注声明版本与本 job 的 8.30.1 对齐。
- 版本固定：gitleaks CLI 8.30.1、trivy CLI v0.70.0、semgrep==1.189.0 显式固定；action 用 `@v7`/`@v5`/`@v3`/`@v0.36.0` 标签。

## 风险与边界

- cross-language 未检查后台 uvicorn 的退出码，只有健康检查超时才 `cat` 日志失败；进程在 job 结束前不被显式回收。
- 契约 secret 为硬编码测试常量（L43、L64），与生产 secret 同名，易被误当作可复用配置。
- Java 21 + Python 3.12 组合固定，与 `checks.yml` 的 Python 3.13 不一致，解释器差异未被覆盖。
- 无 `concurrency`，同分支连续 push 会并跑整套；sca-sbom 与 sast 无缓存，每次全量扫描。
- `pull_request` 全开但无 `paths` 过滤，文档类改动同样触发 Java 构建与两次安全扫描。
