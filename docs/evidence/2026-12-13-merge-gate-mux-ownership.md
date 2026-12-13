# 合并 gate Java 侧证据：WS mux 隧道、会话归属、备份恢复演练（2026-12-13）

## WS mux 隧道（C4）

- 握手鉴权：`POST /api/ws-tickets`（JWT）校验 core 会话归属后签发一次性 ticket（`user+session` 绑定、60 秒、单实例内存，与 nonce 去重同边界）；浏览器连 `/api/remote.mux?ticket=...`，query 必须仅含 ticket。
- 上游握手：网关按 C0 `GET\n/api/remote.mux\nTS\nNONCE\nSHA256("")` 签名（`X-Bookfriend-*` 头），不走浏览器头。
- 首帧校验：仅解析首个 `open` 帧，`sessionId` 必须等于 ticket 绑定会话且 `streamId` 非空；同时**再查一次 core 归属**（防 ticket 签发后会话被撤销，撤销则 1008 断开）；文本/二进制后续帧原样转发，不缓冲、不聚合、不重排。
- 限制：消息缓冲 4MB；单连接 30 分钟上限（`BTXT_MUX_MAX_LIFETIME_MINUTES`，默认 30）由网关主动关闭；上游连接失败 1011。
- 指标：`gateway_mux_active`、`gateway_mux_connections_total`、`gateway_mux_rejected_total`。
- 测试（`GatewayProxyIT#muxTunnel`，真实 WS 上游 + wire 级签名校验）：成功透传回显；上游握手签名按 C0 验证通过；ticket 复用 401；缺失 ticket 401；他人 ticket 404；首帧 sessionId 不匹配 1008；票签发后归属撤销（首帧时复查）1008。

## 会话归属联动（C2 Java 侧）

- 创建：`POST /api/harness/books/{bookId}/sessions` 先查 core 书归属（非本人 404），成功后按响应 `id` 调 core `/internal/session-owners` 登记；登记失败则删除上游会话并返回 503，避免无主会话。
- 删除：`DELETE /api/harness/sessions/{sessionId}` 成功后（或上游 404）移除 core 映射，失败仅告警。
- 前置校验：`/api/harness/sessions/**`、`/api/harness/books/{id}/sessions`、`/api/books/{id}/**` 在网关先查 core（HMAC C0 签名），非本人一律 404；core 不可用 503。
- 新增 core 内部接口：`GET /internal/books/{bookId}` → `{exists, book_id, owner_user_id}`。
- 测试（`GatewayProxyIT#ownershipGuardsAndSessionLinkage`）：越权 404（不触达 Python）；创建登记 body `session_id/book_id/user_id` 与签名断言；删除带动 `user_id`；非本人创建书会话 404。

## compose 修复与冒烟

- 修复：commerce-core 增加 `uploads:/data/uploads` 命名卷（此前上传落在容器层，备份脚本假设卷存在）。
- 修复：网关代理此前只透传 Content-Type/Accept/Authorization/X-Request-Id，导致经网关下单/支付缺失 `Idempotency-Key` 而 500；已补透传并加 `GatewayProxyIT` 断言（stub 回显 header）。
- 冒烟（服务器，`scripts/compose-smoke.sh`，最终镜像重建后）：注册 → `/commerce/catalog/books` 上传（book id=5）→ 列表 1；未认证 `/api/**` 401；无 Python 上游 502；`SMOKE_EXIT=0`；随后经网关带 `Idempotency-Key` 下单成功（`PENDING_PAYMENT`）。
- 真实业务经网关闭环：注册 → 管理端产品（SQL 种子 `drill-pack`，100 credits / 1000 分）→ 下单 2 件 → 支付（MOCK 成功）→ 履约发行 credit lot（200）→ 退款（lot 置 REFUNDED）→ 钱包查询；全部经 `/commerce/**` 网关代理完成。

## 备份恢复演练（含真实流水）

- 备份：`scripts/backup.sh` → `foundation.sql.gz`（mysqldump 单事务，6.8K）+ `uploads.tar.gz`（含上传文件）。
- 恢复：临时 `mysql:8.4.13`（127.0.0.1:3307，独立凭据），导入 dump。
- 行数逐一比对与源库一致：cat_books 4、cat_products 1、acct_users 8、ord_orders 1、pay_payments 1、pay_refunds 1、wlt_token_txns 2、wlt_token_entries 4、wlt_pay_txns 2、wlt_pay_entries 4、wlt_credit_lots 1、common_audit 2、common_outbox 1、recon_reports 0，全部 src=dst。
- 账务不变量（与 `ReconMapper` 同口径）在源库与恢复库均为 0：token 借贷平衡、pay 借贷平衡、USER_CREDIT/USER_FROZEN 负债、lot 一致性、SALES_PAYABLE 净额、SETTLED 预留=usage。
- 恢复库抽样：credit lot 1 条 `REFUNDED`（授予 200、已用 0）、pay_payments 1 条 `SUCCEEDED` 2000 分、pay_refunds 1 条 `SUCCEEDED` 2000 分，与源库一致。
- 演练容器与临时 SQL 已清理。

## 独立审查与处置（2026-12-13）

独立子代理审查（只读）发现并已修复：

- `/api/sessions/{id}/journal` 旧路由未纳入网关闭环 → 已加前置归属校验（非本人 404，`GatewayProxyIT` 覆盖）；`/api/books` 列表按 sub 过滤仍属 Python C2 合并 gate。
- 网关转发丢失 `Idempotency-Key`（经网关下单/支付 500）→ 已透传并加测试；上传封禁补尾斜杠变体。
- mux 上游握手缺 `X-Btxt-Context`（C2 逐握手签发）→ 已注入 60 秒上下文与签名，stub 侧验签后才接受握手；HTTP 上下文 exp 由 JWT 剩余有效期改为 `min(now+60s, JWT exp)`。
- 请求体先 `readAllBytes` 再判 85MB → 改为 Content-Length 预检 + 流式累计上限，避免 512M 容器被大包打爆。
- mux 关闭竞态与泄漏：关闭早于登记、桥接表不清理、同步发送异常 → 统一幂等 cleanup、关闭后登记复查、发送异常关闭连接、活跃/连接计数修正、调度器 `@PreDestroy` 关闭。
- 分片帧：首帧仅在校验时聚合，通过后按 `isLast` 原样转发；二进制转发保留分片标志。
- 备份/恢复脚本：`restore.sh` 增加 uploads/python-data 卷恢复（卷名可用 `BTXT_COMPOSE_PROJECT` 覆盖），`backup.sh` 显式提示缺失卷；演练验证 uploads 卷文件数 源=归档=恢复 2=2=2。
- 存量会话回填：新增 `scripts/backfill_session_owners.py`（Python 存量会话 → core `cat_session_owners`，需书先经 C3 导入并归属管理员）；生产环境网关对内部密钥缺失 fail-fast。

### 聚焦复审（第二轮，只读）

- 发现 MAJOR：Python `internal_auth.py` 在密钥非空时对所有 `/api/**`（HTTP 与 WS 握手）强制 C0 验签，而网关 HTTP 转发此前只注入 `X-Btxt-Context`、未带 `X-Bookfriend-*` 签名 → 启用内部密钥后网关所有 `/api/**` 转发将 401。已改为所有上游 HTTP 请求（含会话清理 DELETE）附加 C0 签名；`GatewayProxyIT` 的 Python stub 对所有路径验签（失败 401），断言 `/api/harness/ping` 返回 `"signed":true`。
- 同轮修复：`scripts/backfill_session_owners.py` 的列表/详情 GET 同步签名；`backup.sh` 卷名前缀支持 `BTXT_COMPOSE_PROJECT`，与 `restore.sh` 对齐。
- 实测（网关→真实 Python）：compose 网关（compose 默认内部密钥）启动后，以 `python:3.12-slim` 在同网络启动真实 `bookfriend.server:app`（同密钥；pip 走服务器阿里云镜像 8 秒完成）。Python `/api/health` 200；未签名直连 `/api/does-not-exist` 401；经网关带 JWT 的 `GET /api/does-not-exist?probe=1` 返回 404、`GET /api/%64oes-not-exist?probe=1` 返回 404（编码路径验签一致）、`POST`（带 body）与 `DELETE` 返回 405（验签先于路由，均非 401 且响应无“鉴权失败”）、`/api/health` 200，错误响应均为 C5。复现脚本 `scripts/live_python_c0.sh`（退出自动清理容器）。

### 聚焦复审第三轮（审核签名修复本身，只读）

结论：zero_blocking；3 项 MINOR 已全部处理：

- 路径规范化偏差：网关按原始 `getRequestURI()` 签名，Python 按 ASGI 解码后的 `scope["path"]` 验签（如 `/api/%65ncoded` 会 401，fail-closed，当前路由均为 ASCII 不受影响）。已改为签名时解码 path、查询串保持原样；`GatewayProxyIT` 增加编码路径与带 query 的签名断言；实测编码路径经网关返回 404。
- IT stub 缺口：`/api/harness/books/7/sessions`（会话创建）、`/api/boom`、`/api/missing` 此前未验签 → 已全部接入 stub 验签（失败 401）。
- 实测脚本偏窄：`live_python_c0.sh` 增加网关 `PYTHON_AI_BASE_URL` 指向断言，以及编码路径、POST body、DELETE 三类经网关探针（验证先于路由：编码路径 404；POST/DELETE 405 且无鉴权失败文案）。

残余（已登记，不阻断 foundation gate）：`/api/books` 列表过滤与 Python 侧上下文校验属 C2 垂直线；ticket 存储为单实例内存（与 nonce 去重同边界）；30 分钟上限由调度器实现（未做 30 分钟级集成测试）；compose 不含 python-ai 服务与 python-data 卷（Python 部署属垂直线，备份脚本对缺失卷显式跳过）；`foundation.yml` 的 Actions 版本已按公开证据更正（setup-java@v5、upload-artifact@v7；见 DECISIONS D04 修订），`checks.yml` 为 V1 存量未动（runner 强制 Node 24 运行旧主版本，仅告警）。

## 完成度审计（终审，2026-12-13）

独立只读审计核对 STATE/DECISIONS 声明与仓库工件，处置：

- 修正计数与口径：Python 治理为 843 passed / 4 skipped（原记 842）；对账为七项不变量（`ReconService` 7 个 Check）；并发反例为 200 请求（32 线程池）抢 5 名额；P3 为 12 reactor（聚合器 + 11 子模块）；P6 行不再写“WS 501”（mux 已在合并 gate 完成）。
- `backup.sh` 卷前缀改为 `${BTXT_COMPOSE_PROJECT:-btxt-foundation}`，归档名与 `restore.sh` 对齐；服务器实跑验证：`foundation.sql.gz`、`uploads.tar.gz` 归档成功（当次 6.8K / 261B，大小随业务数据变化），缺失的 `python-data` 卷显式跳过。
- 残余登记：compose 无 python-ai 服务与 python-data 卷（Python 部署属垂直线）；CI Actions 版本标签需推送时核验。
- 核对通过项：5 个 compose 服务 + uploads 卷；mux/归属 7 个类与 core 内部接口；ARCHITECTURE SHA 与 DECISIONS 一致；10 份证据文件齐全；14 张 drill 表齐备。

## 门禁结果

- 全量 `mvn -B -ntp verify`（服务器，Testcontainers，host 网络，签名路径规范化后复跑）：BUILD SUCCESS；core 9/9、gateway 5（`GatewayProxyIT` 3 + `WsTicketServiceTest` 2）、contract 10（9 通过 + `PythonLiveContractTest` 无环境变量跳过）。
- compose 重建后冒烟复跑：注册 → `/commerce/catalog/books` 上传（book id=7）→ 列表 1；未认证 `/api/**` 401；无 Python 上游 502；经网关带 `Idempotency-Key` 下单 `PENDING_PAYMENT`。
- 网关→真实 Python C0 实测通过（见“聚焦复审”实测：未签名 401；经网关 GET 404、编码路径 404、POST/DELETE 405 且无鉴权失败、`/api/health` 200；`LIVE_C0_OK`）。

## 仓库合并收尾（2026-12-13）

- 提交：`feat/foundation` → `46036e1`（新增 158 文件，platform + CI；树共 719）、`668d662`（IT 修复）、`20a9d5a`（pom 清理）；`chore/v2-governance` → `1a74c78`（Python 治理）、`779d91d`（文档/1044 修正/证据）、`c5c6ffe`（门禁 provenance）。
- CI 首跑与修复：GitHub Actions `foundation` 首跑失败——`fileStorage` 初始化默认 `/data` 在非 root runner 上 `AccessDenied`（服务器 root 构建掩盖）；修复：`AccountFlowIT`/`MyBatisMySqlIT` 按其余 IT 既有模式把 `btxt.uploads.dir` 覆盖到临时目录。复跑 `foundation` 与 `checks` 全绿（含 cross-language job）。另：`668d662` 推送的 V1 `checks`（run 49101801355）曾因存量用例 `test_dispose_interrupts_child` 偶发失败，与本次改动无关，后续运行恢复全绿。
- 合并顺序（1044 §4）：`feat/foundation` → main（`5a4723f`），随后 `chore/v2-governance` → main（`590820c`）；origin（WhereLee/novels-harness）与 ecs（`/srv/git/btxt-v2.git`）均已推送。
- 合并后验证：GitHub main `checks` 通过；本地 main 树 V1 gate 全绿（pytest/ruff/audit/conformance/recovery/e2e/perf/ledger，provenance 绑定合并后 main）；服务器从 bare 仓库干净检出（`/root/workspace/btxt-v2`，main@`590820c`）`mvn verify` BUILD SUCCESS（core ITs、gateway 5、contract 10=9+1 skip）。
- 仍然阻断（垂直线）：Python C1 用量上报、C2 上下文校验/列表过滤、C3 导入端点；基座线已合入 main，C1–C3 完成前阻断垂直线合入与生产发布（本线不改 Python 行为）。

## 合并后自检（独立只读子代理，2026-12-13）

结论：zero_blocking。8 项核验全过——Git 三端一致（本地/origin/ecs/服务器均 `ac941f0`，树 clean）；CI 成功（`checks` run 49102309750 @590820c、49102769783 @ac941f0；`foundation` 49102047270 @20a9d5a）；本地门禁复跑 8 项全 passed（pytest 843/4 skip、artifact 恢复后树 clean）；文档与历史一致（8 个 SHA 均为 commit、V2-D05 blob 一致、V2-D06 在、1044 §17 P5 为 mux）；代码存在性（12 reactor、解码路径签名 `GatewayProxyController:327`、ticket 即用即删、归属性校验、internal 三组映射、6 脚本、5 服务 + uploads 卷）；垂直线边界（Python 无 `/internal`、无上下文校验、无导入端点；参数配置化）；安全卫生（无真实凭据入库）。

5 项 minor 处置：① 文件数口径改为"新增 158（树共 719）"（STATE 与本文）；② 阻断措辞改为垂直线合入/生产发布（本文、DECISIONS V2-D06、1044 §5，注明基座 P7 已完成）；③ 补记 `668d662` 推送的 V1 `checks`（run 49101801355）存量用例 `test_dispose_interrupts_child` 偶发失败，后续恢复全绿；④ 服务器工作副本 `origin/main` 跟踪滞后（`10ca37c`）已 fetch 修正，HEAD `c0e5543`；⑤ `compose-smoke.sh` 增加上游不可用 502 断言（默认 502、可 `EXPECT_UPSTREAM` 覆盖），服务器实测通过（book id=8、anonymous=401、upstream=502）。
