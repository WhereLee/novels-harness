# 2026-12-14 G0-R cross-language CI job 预跑（Python live + Java 契约）

- 执行窗口：2026-12-14 03:21–03:23 CST（服务器日志为 UTC，19:21–19:22Z）。
- 性质：A-B3（push 后跑 CI）未获授权；本单按 `.github/workflows/foundation.yml` 的 `cross-language` job（行 43–78）逐步骤在服务器 `<ecs-host>` 复现，提前暴露首跑风险。只读仓库：无 commit/push、无代码改动；未重启/变更既有 `btxt-foundation-*` 五容器。
- 密钥纪律：`BOOKFRIEND_INTERNAL_AUTH_SECRET=ci-contract-secret-0123456789` 为 workflow 内合成值；主机一律 `<ecs-host>`/`<key>`。

## 1. 结论

| 检查 | 结果 |
|------|------|
| Python 服务健康 | 通过：容器启动到 `/api/health` 返回 200 共 **13s**（含容器内 `pip install`；uvicorn 本身约 2s 就绪），在 workflow 60s 预算内 |
| Java 契约测试 | 通过：`PythonLiveContractTest` **真跑（tests=1, skipped=0）**，BUILD SUCCESS |
| 镜像偏差 | 无回退：`python:3.12-slim`、`maven:3.9-eclipse-temurin-21` 服务器本地已有，未被白名单拦截 |

## 2. 打包与上传（CI checkout 等价树）

```bash
git ls-files -z -co --exclude-standard > /tmp/g0r-files.z
tar --null --exclude='.git' --exclude='target' --exclude='.env' \
    --exclude='.env.*' -T /tmp/g0r-files.z -czf /tmp/g0r-<ts>.tar.gz   # 784 条目，1.87MB
scp -i ~/.ssh/<key> /tmp/g0r-<ts>.tar.gz root@<ecs-host>:/tmp/
ssh ... 'mkdir -p /tmp/g0r-<ts> && tar xzf /tmp/g0r-<ts>.tar.gz -C /tmp/g0r-<ts>'  # 784 文件
```

偏差：文件清单用 `git ls-files -co --exclude-standard`（同 G0-Q 口径），额外排除了 `.gitignore` 忽略项（`web/node_modules`、`target`、`__pycache__`、`logs/`、`data/library` 等运行时目录），以对齐 CI 只检出 git 跟踪内容的事实；`-z/--null` 保证含中文文件名（如 `docs/开发1044.md`）正常。`.env.*` 通配同时排除了 `.env.example`（CI 树含之），该文件对本测试无运行时作用。

## 3. Python 侧（workflow 行 47–64 等价）

```bash
docker run -d --network host -v /tmp/g0r-<ts>:/repo -w /repo --name g0r-py \
  python:3.12-slim sh -c 'pip install fastapi uvicorn python-multipart && \
  PYTHONPATH=src BOOKFRIEND_INTERNAL_AUTH_SECRET=ci-contract-secret-0123456789 \
  python -m uvicorn bookfriend.server:app --host 127.0.0.1 --port 8199'
# 宿主轮询：curl -sf http://127.0.0.1:8199/api/health
```

- 端口 8199 启动前为空闲（`ss -ltnp` 无占用）；`--network host` 使 127.0.0.1:8199 与宿主等价，workflow 的宿主 curl 轮询语义被完整复现。
- 日志（UTC）：`Successfully installed fastapi-0.168.0 uvicorn-0.56.0 python-multipart-0.0.34 pydantic-2.14.4 ...` @19:21:54.5Z；`Application startup complete` @19:21:56.86Z；宿主 `curl` 于轮询第 13 秒命中健康。
- 健康响应摘要：`{"ok":true,"model":"mimo-flash","library":"/repo/data/library",...}`，启动期无外呼（provider 未配置 key）。

偏差：workflow 中 `pip install` 是独立 step，本单把它并入容器内先后执行，因此 13s 是"pip+启动+健康"总耗时（对 60s 预算仍大幅有余）；pip 未钉版本（CI 同样未钉），本次解析到 fastapi 0.168.0 / uvicorn 0.56.0，属 CI 侧同源不确定性。

## 4. Java 侧（workflow 行 65–78 等价）

```bash
docker run --rm --network host -v /tmp/g0r-<ts>/platform:/src -v /root/.m2:/root/.m2 -w /src \
  -e BTXT_PYTHON_BASE_URL=http://127.0.0.1:8199 \
  -e BOOKFRIEND_INTERNAL_AUTH_SECRET=ci-contract-secret-0123456789 \
  maven:3.9-eclipse-temurin-21 mvn -B -ntp -pl foundation-contract -am test \
  -Dtest=PythonLiveContractTest -Dsurefire.failIfNoSpecifiedTests=false
```

Maven 输出摘要（t=19:22:20–32Z，`/root/.m2` 热缓存）：

```text
Reactor: btxt v2 platform(1) foundation-common(2) ... foundation-contract(10/10)
[INFO] Running com.btxt.foundation.contract.PythonLiveContractTest
[INFO] Tests run: 1, Failures: 0, Errors: 0, Skipped: 0, Time elapsed: 0.539 s
[INFO] BUILD SUCCESS   (Total time: 11.983 s)
```

Surefire XML（`foundation-contract/target/surefire-reports/TEST-...PythonLiveContractTest.xml`）：`tests="1" errors="0" skipped="0" failures="0"`，testcase `javaSignatureAcceptedByPython time="0.196"`。该用例断言：正确签名 → 404（路径不存在但已通过 Python HMAC 校验）、篡改签名 → 401、过期时间戳 → 401——tampered=401 证明校验逻辑真实运行在 Python 进程内，测试非跳过、非 mock。

环境等价：CI 的 setup-java 21 在本单为镜像内 Temurin 21；env 两变量与 workflow 逐字一致。注：Maven 在挂载副本内构建（`target/` 写于 `/tmp` 临时树），不影响仓库。

## 5. 偏差与残余

| 项 | 说明 |
|----|------|
| 运行载体 | CI 用 runner 系统 Python 3.12 + setup-java 21；本单用官方镜像等价执行，命令/参数/端口/env 逐字对齐，非行为差异源 |
| pip 未钉版本 | CI 与本单均 `pip install fastapi uvicorn python-multipart` 裸装，本次解析到 2026-12 最新版；GitHub runner 首跑版本可能随上游漂移 |
| 打包口径 | 不含 `.env.example`（`.env.*` 通配所致）；排除 `.gitignore` 忽略项以对齐 CI checkout |
| **残余** | GitHub runner 侧仍须 A-B3 push 后真跑 `cross-language`（actions 版本、setup-python/setup-java 缓存、runner 网络行为均未在本单覆盖）；本单不构成 A-B3 授权 |

## 6. 清理

- 服务器：`docker rm -f g0r-py`；删除 `/tmp/g0r-<ts>`（含 Maven 生成的 `target/`）、tar 包、mvn 日志、health 临时文件；复核 `ls -d /tmp/g0r*` 无结果、`docker ps -a` 无 g0r 容器。
- 既有五容器未重启：`btxt-foundation-quota-gateway-1` Up 11h、`commerce-core-1` Up 13h、`redis-1`/`kafka-1`/`mysql-1` Up 15h（与开工时一致）。
- 未拉取/删除任何镜像；本机临时 tar 与文件清单已删除；仓库仅新增本证据文件（git 只读，无 commit/push）。
