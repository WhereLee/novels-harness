# 2026-12-14 G0-S：代码优先独立审查与编码路径绕过修复

- 审计基线：HEAD `b3ed1c3`（工作树干净）；本轮修复为用户要求的"以代码实际为主，而非注释和文档"审查的产出。
- 方法：Round A（规格盲测）/ Round B（实现对抗，真实内嵌 Tomcat 实测）/ Round C（证据与 CI 审计）三轮独立子代理并行；修复由独立修复代理执行；Round D（独立复验子代理，自建工装）确认反例失效与无回归。所有结论以代码/运行行为为准，不采信文档自述。

## 审计确证的阻断项（已修复）

### B1：core `/internal/**` HMAC 编码路径绕过

- 根因：`InternalHmacFilter.shouldNotFilter` 用原始 `getRequestURI()` 判定 `/internal/` 前缀，而 Tomcat/Spring Security/MVC 按解码路径路由；`SecurityConfig` 对 `/internal/**` 为 permitAll，过滤器是唯一防线。
- 最小反例（真实 Tomcat）：`GET /internal/ping` → 401（负控制）；`GET /%69nternal/ping` → 200 `pong`（未签名直达控制器）。
- 修复：`shouldNotFilter` 先做单次百分号解码（与 Spring 单次解码语义一致：非法序列原样、`+` 不解码、按 UTF-8 组串）再判前缀；验签 target 保持原始 URI+原始 query（与网关 `CoreInternalClient` 签名口径逐字节一致，未改动）。
- 回归测试：`InternalHmacFilterEncodedPathTest`（MockMvc，含控制器命中计数与非空转对照）。

### B2：gateway 归属鉴权编码路径绕过

- 根因：`GatewayProxyController.api()` 的 book/session 路由正则与上传迁移判定匹配原始 `getRequestURI()`；编码 bookId/sessionId 不匹配任何受控分支，落入兜底 forward 且不触发归属查询；Python 按解码路径路由（网关为唯一 owner 执法点）。
- 最小反例：`POST /api/harness/books/%37/sessions` → 200 且 Python 收到原始编码路径、core 归属查询从未发生；字面量路径 → 503（负控制，归属查询已发生）。
- 修复：`api()` 内一切鉴权/路由判定改用解码路径；转发目标仍为原始 URI（与 Python 单次解码语义一致）；解码 sessionId 用于 core 归属查询与登记/删除。
- 回归测试：`GatewayEncodedPathIT`（failsafe；断言字面量与编码 bookId 均触发 `/internal/books/7` 查询、编码 sessionId 触发 `/internal/session-owners/abc` 查询、归属路由 `PYTHON_HITS=0`）。

## 修复后独立复验（Round D，自建工装）

- B1 矩阵（真实内嵌 Tomcat，裸 socket）：`/internal/ping`=401（负控制）；`/%69nternal/ping`、`/inte%72nal/ping`、`/i%6Eternal/ping`、`/%69%6Eternal/ping`、`/internal/%2e%2e/ping`、`/internal/%E4%B8%AD/ping` 均=401 且控制器零命中；`%2569` 双重编码=403、`%2F` 编码斜杠=400、`/public/x%41y` 合法编码=200（无误杀）、正确签名正控制=200。灵敏度对照：把未修复过滤器放回同一工装可复现 200 绕过，证明 401 由修复产生。
- B2 矩阵（真实网关 + stub core/python）：字面量与 `%37`/`%33%37`/`%61bc` 编码变体全部触发 core 归属查询（命中计数=1）且 `PYTHON_HITS=0`；`%2537`/`%2561bc` 双重编码=401；`7%2Fsessions`=400；合法无归属路由（`/api/books`）正常转发 1 次（计数有效）。
- 交叉一致性：core 过滤验签 target 仍为原始 URI+query；网关对 Python 签名仍为解码路径+原始 query，与 `src/bookfriend/internal_auth.py`（ASGI 单次解码 path+原始 query）验签一致。

## 回归与门禁（原样数字）

- `mvn -pl foundation-app-core,foundation-app-gateway -am test`：common 19 / core 49（含新增 6）/ gateway 60，Failures 0、Errors 0、Skipped 0，BUILD SUCCESS。
- `mvn -pl foundation-app-gateway -am verify -Dit.test='GatewayEncodedPathIT,GatewayPythonForwardBlockedIT,GatewayLocalDirectPassIT'`：Tests run 6（3/2/1），Failures 0、Errors 0、Skipped 0，BUILD SUCCESS。
- `python scripts/anchors_gate.py`：GATE PASS（57/57，冻结哈希 `9ac7c0bc…`），exit 0。
- `python scripts/resource_budget_check.py`：BUDGET PASS（6080 MiB / 上限 6144），exit 0。
- 改动面：仅 `InternalHmacFilter.java`、`GatewayProxyController.java` 及两个新增测试；无调试残留、无其它文件改动。

## 用户明确移出范围（未修复，保留为观察项）

- B3：prod overlay 未以 `${VAR:?}` 强制 `MYSQL_PASSWORD`/`MYSQL_ROOT_PASSWORD`，base compose 的 `btxt_dev`/`root_dev` 默认值在 prod 渲染中仍生效（用户指示不做，已回退）。
- B4：`platform/scripts/backup.sh` 按 `-mtime +7` 保留约 7-8 份日备，与 `docs/RESOURCE_BUDGET_20261213.md` E14（常驻最近 2 份/0.2GiB）及 RUNBOOK"保留 7 天"互相矛盾（用户指示不做，已回退）。

## 其它观察项（本轮不修）

- `.gitleaks.toml` 为整路径 allowlist（`docs/evidence/**`、`platform/**/src/test/**`），与"仅放行 synthetic 合成值"的措辞不符；当前 CI secret-scan 通过仅说明已扫范围无命中。
- `resource_budget_check.py` 无 PyYAML 时回退行扫描可被 flow 风格 overlay 资源声明绕过（CI 固定安装 pyyaml==6.0.3，CI 可信；本地绿≠CI 绿）。
- 锚点门禁阶段列仅校验 token 合法性，未钉死每 ID 的具体阶段值。
- G0 证据无机器可读 provenance 头，`evidence_provenance.py` 的 code paths 白名单不覆盖 `platform/**`、`.github/**`。
- `stop_grace_period` 仅覆盖两个应用服务；JRE 镜像是否含 curl（compose healthcheck 依赖）本机无 docker 不可复验。
- 证据文档陈旧计数（g0-h"52 用例/8 模块"、g0-e"42/0/42"、g0-r 行号）未回链修订。

## 残余风险

1. 双重编码变体当前由 Spring Security 兜底拒绝而非过滤器本身；若 `/internal/**` 安全配置放宽需同步收紧过滤器的 decode 覆盖。
2. 分号路径参数（`/internal;x/...`）是 `startsWith` 前缀判定的先天盲区，当前由 Tomcat/Spring 以 400/403 兜住。
3. `decodePath` 在 core 与 gateway 各存一份手写实现，需同步维护。
4. 网关"鉴权用解码路径、转发原始路径"的正确性依赖下游单次解码；若引入二次解码中间层可复发同类问题。
5. 本轮 Python 侧为 stub，未做真 uvicorn 端到端编码会话验证；建议 Python 环境可用时补一次 E2E。

## CI（修复提交 `8554a7c` push 后 GitHub Actions 实跑）

- foundation run 49185575255：success（含 `mvn verify` 全量单测 + 全部 failsafe IT 与 cross-language 契约、secret-scan、sca-sbom、sast）。
- docs-gates run 49185575213：success（anchors_gate 57/57、resource_budget_check）。
- checks run 49185575157：success。

## 裁决

- 本轮范围内：B1、B2 均已闭环（行为级证据：负控制 + 反例矩阵 + 灵敏度对照 + 独立复验），回归与门禁全绿，判定 **zero_blocking**。
- B3/B4 按用户指示不做，作为待决观察项留档；其余观察项不构成本轮阻断。
- 本文件取代此前 G0 closure 文档中"已闭合"的自述结论；以本文件与代码实际为准。
