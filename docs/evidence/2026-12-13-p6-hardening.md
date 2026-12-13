# P6 硬化证据（2026-12-13）

- Java 全量：服务器 `mvn -B -ntp verify` BUILD SUCCESS；core 8/8、gateway 1/1、contract 10 项（9 通过 + `PythonLiveContractTest` 无环境变量时跳过）。
- 并发反例：200 请求（32 线程池）抢 5 名额，成功恰好 5、`sold=5`、无异常；限购/售罄用条件更新，关单经 outbox 释放后可再购。
- 对账：`ReconService` 七项不变量（token/pay 两本账借贷平衡、USER_CREDIT/USER_FROZEN 余额、lot 一致性、SALES_PAYABLE 净额、结算预留=usage）；注入 50 credits 差异后报告 `MISMATCH` 且不改账；每日 02:00 调度；`recon_mismatch_total` 指标。
- 审计：`common_audit`；ORDER_PAY / ORDER_REFUND / FLASHSALE_PURCHASE 落库并在 PurchaseFlowIT 断言；request_id 透传。
- 指标：`quota_reserved/settled/late_usage/released/expired_total`、`flashsale_allocated_total`、`order_fulfilled_total`、`outbox_dead_total`、`recon_mismatch_total`。
- 运维脚本：`scripts/backup.sh`（mysqldump 单事务 + uploads/python-data 卷 + 7 天滚动）、`restore.sh`、`replay_outbox.sh`。
- 网关闭环：JWT 校验；`/api/auth/**`→core；`/commerce/**`→core（补 `/api` 前缀）；`/api/**`→python 并注入 `X-Btxt-Context` 签名（裸 HMAC，C2 口径）；`POST /api/books`、`/api/books/{id}/replace` 返回 410 `USE_COMMERCE_UPLOAD`；C5 状态→code 映射与 request_id。
- 合并 gate 补充（证据 `docs/evidence/2026-12-13-merge-gate-mux-ownership.md`）：WS mux ticket + 首帧校验 + 逐帧透传 + 30 分钟上限；网关会话归属登记/删除/前置校验；compose uploads 命名卷；备份→临时 MySQL 恢复演练（行数一致、七项账务不变量 0）。
- compose 冒烟（服务器，`scripts/compose-smoke.sh`）：`docker compose --profile apps` 启动 mysql/redis/kafka/commerce-core/quota-gateway；经网关注册 → `/commerce/catalog/books` 上传返回 `book id=1` → 列表 1；未认证 `/api/**` 401；无 Python 上游时 502 `UPSTREAM_ERROR`；`SMOKE_EXIT=0`。修复：网关关闭 multipart 解析（否则 DispatcherServlet 预解析导致代理丢 body）；核心缺 part 映射 400。
- 待办：Python C1–C3（垂直线，合并 gate）。
