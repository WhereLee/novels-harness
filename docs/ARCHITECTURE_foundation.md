# 基座线架构（P2 冻结稿）

> 状态：冻结（2026-12-13，Round A/B + 聚焦复审 zero_blocking）。冻结 SHA 记录在 `docs/DECISIONS.md` V2-D05；变更须走 DECISIONS 并版本化修订。
> 依据：`docs/开发1044.md` §5–§17、`docs/PLAN_PYTHON_JAVA_20261209.md` §3、`docs/RESEARCH_foundation_20261213.md`。

## 1. 约束

- 单机 4C8G / 40G；生产级、高可用按“设计有、关键路径有、备份可恢复”落实，不做多可用区。
- 模块化单体，最多两个进程；不引入微服务、Nacos/Sentinel/Seata。
- 基座不改 Python 链路；需要 Python 配合的契约在本文冻结，Python 实现归垂直线，合并前完成。
- 金额与 token 一律整数（分 / credits），禁止浮点。

## 2. 系统上下文与进程

| 进程 | 端口 | 职责 | 暴露 |
|---|---|---|---|
| `quota-gateway` | 8080（将来 80/443） | 浏览器唯一入口：静态资源、JWT 会话、CSRF、限流、额度预留、`/api/**` 反向代理到 Python（含 WS mux）、`/commerce/**` 路由到 commerce-core | 公网（安全组按需） |
| `commerce-core` | 8081 | 全部商业领域 + `/internal/**`（HMAC）：账号、书库归属、上传、商品、订单、支付、钱包账本、抢购、额度、审计 | 仅 Docker 内网 |
| `python-ai`（垂直侧） | 8000 | V1 原样：harness、模型、检索、知识库；只经 quota-gateway 与 commerce-core 访问 | 仅 Docker 内网 |
| MySQL 8.4.13 / Redis 8.12.2 / Kafka 4.4.0 | 3306/6379/9092 | 数据、缓存/限流/nonce、领域事件 | 仅 Docker 内网 |

- 浏览器 → quota-gateway：`/` 静态（web 构建产物，可后挂载）、`/commerce/**` 商业 API、`/api/**` AI 代理。**上传入口在网关封禁**：`POST /api/books`、`POST /api/books/{id}/replace` 返回 410 `USE_COMMERCE_UPLOAD`；上传统一走 `/commerce/uploads` + C3，避免与 Python 已有的“整文件入内存并解析”冲突（`src/bookfriend/server.py:534,571`）。
- quota-gateway → python-ai：HTTP 转发 + WS mux 升级（`/api/remote.mux`），附加租户上下文签名；不缓冲、不聚合、不重排。
- quota-gateway/commerce-core → python-ai 的内部调用与 python-ai → commerce-core 的上报均走 HMAC（§9）。
- Python 不对外暴露端口；租户隔离在网关与 commerce-core 校验，Python 侧校验见契约扩展 C2。

## 3. Maven 模块与依赖规则

```
platform/
  pom.xml                       聚合 + BOM
  foundation-common             错误模型、HMAC、幂等键、审计注解、Web/日志配置
  foundation-account            账号、JWT、refresh token、角色
  foundation-catalog            书库、上传记录、商品与 token 包
  foundation-wallet             复式账本、余额物化、对账
  foundation-order              订单、状态机、超时关闭
  foundation-payment            虚拟支付、回调、退款
  foundation-flashsale          活动、库存、抢购下单
  foundation-quota              预留/结算/释放、用量、定价换算
  foundation-app-core           core 进程装配（含 internal API、outbox、调度）
  foundation-app-gateway        quota-gateway 进程（安全、路由、WS/HTTP 代理、静态）
  foundation-contract          契约 fixture、HMAC 向量、跨语言 wire 测试
```

依赖方向：`app-* → 领域模块 → common`；领域模块之间只允许单向依赖：`order → catalog`、`payment → order, wallet`、`flashsale → catalog, order`、`quota → wallet`、`account ← 所有`（仅身份查询接口）。禁止反向依赖与跨模块访问对方表；由 ArchUnit 门禁。

模块对外只暴露 `api` 包（应用服务接口 + DTO）；`spi` 包用于跨模块事件；`internal` 包禁止跨模块引用。跨模块一致性用同库事务；跨进程一致性用 outbox（§6.4）。

## 4. 数据模型（MySQL，单库 `foundation`，表前缀分模块）

通用列：`id BIGINT PK AUTO_INCREMENT`、`created_at/updated_at DATETIME(3)`、`version INT`（乐观锁）；金额/额度 `BIGINT`。

### 4.1 account（acct_）
- `acct_users(id, username UNIQUE, password_hash, display_name, role ENUM(USER,ADMIN), status ENUM(ACTIVE,DISABLED), must_change_password BOOL DEFAULT FALSE, last_login_at)`
- `acct_refresh_tokens(id, user_id, token_hash UNIQUE, expires_at, revoked_at, ua_hash, ip_hash)`
- 角色仅两枚；管理员不预设内置账号，首个管理员由部署脚本以环境变量创建并强制改密。

### 4.2 catalog（cat_）
- `cat_books(id, owner_user_id, title, source, upload_id, status ENUM(REGISTERED,PARSING,READY,FAILED), parser_job_id, fingerprint CHAR(64), created_at)`，索引 `(owner_user_id, created_at)`。
- `cat_uploads(id, owner_user_id, original_name, sha256, size_bytes, storage_key, status ENUM(STORED,IMPORTING,IMPORTED,FAILED), created_at)`；`storage_key` 相对 `/data/uploads`，文件仅落盘不解析。
- `cat_products(id, sku UNIQUE, name, kind ENUM(TOKEN_PACK), token_amount BIGINT, price_cents BIGINT, status ENUM(ACTIVE,INACTIVE), version)`。
- `cat_session_owners(session_id VARCHAR(64) PK, book_id BIGINT, user_id BIGINT, created_at)`：网关在会话创建成功后登记、删除时移除；用于 `/api/harness/sessions/**` 的对象级授权（C2）。

### 4.3 order（ord_）
- `ord_orders(id, order_no UNIQUE, user_id, product_id, product_snapshot_json, quantity, amount_cents, status ENUM(CREATED,PENDING_PAYMENT,PAID,FULFILLED,REFUNDED,CLOSED), idempotency_key VARCHAR(64) NOT NULL, paid_at, closed_at, refunded_at, version)`，`UNIQUE(user_id, idempotency_key)`。
- `ord_order_items` 预留（当前一单一商品，表仍建，禁止把商品信息只放 JSON）。

### 4.4 payment（pay_）
- `pay_payments(id, payment_no UNIQUE, order_id, user_id, amount_cents, channel ENUM(MOCK), status, external_txn_id UNIQUE NULL, idempotency_key VARCHAR(64) NOT NULL, succeeded_at, failed_reason, version)`，`UNIQUE(user_id, idempotency_key)`。
- `pay_refunds(id, refund_no UNIQUE, user_id, order_id, payment_id, amount_cents, reason, status, idempotency_key VARCHAR(64) NOT NULL, succeeded_at, failed_reason)`，`UNIQUE(user_id, idempotency_key)`；`UNIQUE(payment_id)` 保证单笔支付只退一次（全额退款语义）。
- `pay_callbacks(id, payment_no, external_txn_id, payload_sha256, signature, received_at, applied BOOL)`，回调原文另存审计，`UNIQUE(external_txn_id, payload_sha256)` 防重放。

### 4.5 wallet（wlt_）与账本
- `wlt_accounts(id, user_id, available_credits BIGINT, frozen_credits BIGINT, version)`，`UNIQUE(user_id)`，约束 `available>=0 AND frozen>=0`。
- `wlt_credit_lots(id, user_id, source_order_id, granted_credits, consumed_credits, status ENUM(ACTIVE,DEPLETED,REFUNDED), created_at)`；credits 只能由已支付订单发行（发行即建 lot），结算消费按 lot FIFO 扣减，`remaining = granted - consumed`；退款只针对 `consumed=0` 的 lot（§5.3）。
- 两本账，各自平衡：
  - 支付账（CNY）：`wlt_pay_txns(id, txn_no UNIQUE, type, ref_type, ref_id, idempotency_key UNIQUE, status, created_at)` + `wlt_pay_entries(id, txn_id, account_code, direction ENUM(D,C), amount_cents)`。
  - Token 账（credits）：`wlt_token_txns` + `wlt_token_entries` 同构，金额列 `amount_credits`。
- 账户代码：支付账 `PAY_CLEARING`（资产）、`SALES_PAYABLE`（负债）；Token 账 `PLATFORM_ISSUANCE`（权益/发行对冲）、`USER_CREDIT`（负债）、`USER_FROZEN`（负债）、`PLATFORM_REVENUE`（收入）。每笔 txn 借贷合计相等，方向由应用层校验 + 对账复核。
- 余额以 `wlt_accounts` 物化，账本是真相源；二者同事务更新。

### 4.6 flashsale（fs_）
- `fs_activities(id, product_id, name, discount_bp, quota INT, sold INT, per_user_limit INT, starts_at, ends_at, status, version)`，`sold <= quota` 由条件更新保证。
- `fs_allocations(id, activity_id, user_id, order_id, status ENUM(ACTIVE,RELEASED), created_at)`，`UNIQUE(activity_id, user_id, order_id)`；`fs_user_quotas(activity_id, user_id, used INT)`，`UNIQUE(activity_id,user_id)`，条件更新 `used < per_user_limit` 控制每人限购；订单关闭/超时时 allocation 置 `RELEASED` 并释放活动 `sold`（§5.4/§7）。

### 4.7 quota（qt_）
- `qt_products` 不复用：定价表 `qt_pricing_rules(id, provider, model, input_credits_per_k BIGINT, output_credits_per_k BIGINT, reasoning_credits_per_k BIGINT, cached_credits_per_k BIGINT, effective_from, active)`。
- `qt_reservations(id, reservation_no UNIQUE, user_id, session_id, client_message_id, job_type ENUM(chat,knowledge,profile,probe,eval), reserved_credits, actual_credits, unbilled_credits, status ENUM(RESERVED,SETTLED,RELEASED,EXPIRED), usage_json, idempotency_key UNIQUE, expires_at, settled_at)`；`client_message_id` 来自 Python `/messages` 请求体（`app/routes.py:25`），是预留幂等键的一部分。
- `qt_usages(id, reservation_no, outcome ENUM(SUCCESS,CANCELLED,ERROR), prompt_tokens, completion_tokens, reasoning_tokens, cached_tokens, cache_miss_tokens, llm_calls, tool_calls, web_calls, job_type, reported_at, idempotency_key UNIQUE)`。

### 4.8 通用
- `common_idempotency(scope, key, request_hash, response_code, response_body, status, created_at)`，`UNIQUE(scope,key)`；用于所有公共写接口。
- `common_outbox(id, aggregate_type, aggregate_id, event_type, payload_json, status ENUM(NEW,PUBLISHED,DEAD), attempts INT, next_attempt_at DATETIME(3), last_error VARCHAR(500), created_at, published_at)`，索引 `(status, next_attempt_at)`。
- `common_audit(id, actor_type, actor_id, action, target_type, target_id, request_id, ip_hash, before_hash, after_hash, detail_json, created_at)`，只追加。

## 5. 状态机

所有迁移在同一事务内完成：校验当前状态（`WHERE id=? AND status=? AND version=?`）→ 写业务表 → 写账本（如需）→ 写 audit → 写 outbox。非法迁移返回 409 `STATE_CONFLICT`，重复迁移返回 200（幂等读）。

### 5.1 订单 `ord_orders.status`
`CREATED → PENDING_PAYMENT → PAID → FULFILLED → REFUNDED`；`PAID → REFUNDED`（未履约即退款，履约消费者据此跳过发行）；`PENDING_PAYMENT → CLOSED（超时/取消）`；`CREATED → CLOSED`。`REFUNDED`/`CLOSED` 为终态。超时：创建后 15 分钟（配置 `order.timeout`），ShedLock 任务每分钟扫描，`WHERE status=PENDING_PAYMENT AND created_at < now-ttl`。履约迁移必须条件更新 `WHERE id=? AND status='PAID'`，影响 0 行则不发行并结束。

支付成功事务：订单置 `PAID` + 写 outbox `order.paid`；履约消费者（同进程）按订单幂等发行 credit lot、记 token 账、置 `FULFILLED`。履约失败不回滚支付：订单保持 `PAID`，outbox 退避重试，超限进 DLQ 并告警。抢购订单关闭/超时由订单超时处理器写 `order.closed` outbox，抢购模块消费后释放 allocation、`sold` 与 `used`（§5.4、§7），避免 order→flashsale 反向依赖。

### 5.2 支付 `pay_payments.status`
`INITIATED → SUCCEEDED | FAILED | EXPIRED`。虚拟支付网关回调：验签 → `UNIQUE(external_txn_id)` 去重 → 状态迁移 → 订单 PAID → outbox `order.paid`。回调可重复投递，结果一致。

### 5.3 退款 `pay_refunds.status`
`REQUESTED → SUCCEEDED | FAILED`；只允许对 `PAID/FULFILLED` 且未超 `refund.window` 的订单发起；退款金额 = 实付全额（唯一 `payment_id`）。订单迁移：`PAID|FULFILLED → REFUNDED`（条件更新），履约消费者只处理仍为 `PAID` 的订单。Token 侧只对订单对应 lot 判定：`consumed_credits = 0` 且 `available_credits >= lot.remaining` 才可退回；lot 已消费拒绝 `REFUND_LOT_USED`，可用不足拒绝 `REFUND_INSUFFICIENT_AVAILABLE`。成功时支付账 `D SALES_PAYABLE / C PAY_CLEARING`；已履约订单再加 token 账 `D USER_CREDIT / C PLATFORM_ISSUANCE` 并把 lot 置 `REFUNDED`；未履约（PAID）退款没有 token 侧动作，履约消费者按状态条件更新自然跳过。不做按比例退款。

### 5.4 抢购活动 `fs_activities.status`
`DRAFT → SCHEDULED → ACTIVE → ENDED`。ShedLock 按 `starts_at/ends_at` 推进；`ACTIVE → ENDED` 后拒绝新单。抢购模块消费 `order.closed` 事件：allocation `ACTIVE → RELEASED`（幂等），活动 `sold = sold - 1`（条件 `sold > 0`），`fs_user_quotas.used - 1`；已支付订单不释放。

### 5.5 额度预留 `qt_reservations.status`
`RESERVED → SETTLED | RELEASED | EXPIRED`。结算幂等键 `usage:{reservation_no}`；过期任务释放冻结并标 `EXPIRED`。已 `RELEASED`/`EXPIRED` 后的迟到上报：只记 usage、不重复扣款、写审计与告警。

## 6. 复式账本与对账

### 6.1 记账规则（每笔 txn 借贷平衡）

| 业务 | 支付账（CNY） | Token 账（credits） |
|---|---|---|
| 支付成功 | D PAY_CLEARING / C SALES_PAYABLE | — |
| 购买履约（入账） | — | D PLATFORM_ISSUANCE / C USER_CREDIT（发行） |
| 额度冻结 | — | D USER_CREDIT / C USER_FROZEN |
| 用量结算 | — | D USER_FROZEN / C PLATFORM_REVENUE（实际用量） |
| 释放 | — | D USER_FROZEN / C USER_CREDIT |
| 退款 | D SALES_PAYABLE / C PAY_CLEARING（金额） | D USER_CREDIT / C PLATFORM_ISSUANCE（扣回未消耗 credits） |

实现约定：购买入账与 token 发行由同一订单履约事务触发，两本账各写一笔平衡 txn，互不混用单位；`ref_type=order, ref_id=order_id` 关联。表内方向以 `D/C + account_code` 表达，账户可为用户维度（`USER_CREDIT:{user_id}` 逻辑子账户）。

### 6.2 不变量
- 每笔 txn：`sum(D)=sum(C)`；同一 `idempotency_key` 只能成功一次。
- 负债类账户（USER_CREDIT / USER_FROZEN）正常余额在贷方：`available = ΣC − ΣD`，`frozen = ΣC − ΣD`；与 `wlt_accounts` 一致。
- `available >= 0`、`frozen >= 0`；`actual > reserved` 时只按 `reserved` 结算（唯一策略 `overdraft=cap`），超出部分记 `unbilled_credits` 并写审计与指标；不产生负余额。
- lot 一致性：`Σlot.remaining = available + frozen`（仅计已发行且未退款的 lot）。

### 6.3 对账
- 每日 02:00 ShedLock 任务：逐用户重算两本账余额 vs 物化余额；对比 `Σ支付成功−Σ退款成功 = Σ已履约订单金额−Σ已退款订单金额`、`Σ发行 lot−Σ退款 lot = 可用+冻结+已消耗`、`Σ结算预留 = Σusage 记录`、抢购 `sold = ACTIVE allocations 计数`。合并后追加跨源检查：Python turn 数 vs usage 记录数（差异告警）。
- 差异写入 `recon_reports`（id、run_at、scope、diff_json、status ENUM(OK,MISMATCH)），指标 `recon_mismatch_total` 告警；**不自动改账**，只输出报告与人工处置脚本。
- 备份后恢复演练：恢复 MySQL + uploads 到临时实例，重跑对账，OK 才算恢复演练通过。

### 6.4 Outbox 与事件

- 生产者：所有状态迁移与 `common_outbox` 写入同事务；`event_type` 例：`order.paid`、`order.closed`、`payment.succeeded`、`ledger.posted`、`quota.settled`、`audit.appended`。
- 投递器：独立线程 + ShedLock（防多实例重复），`SELECT ... FOR UPDATE SKIP LOCKED LIMIT 100`，投递 Kafka 主题映射 `btxt.{domain}.v1`，消息 key=aggregate_id；成功后置 `PUBLISHED`。
- 失败：指数退避（1s→5m，`attempts`+1），`attempts>10` 置 `DEAD` 并告警；`scripts/replay_outbox.sh` 人工重放。
- 消费：至少一次；消费方按 `event_id`（outbox id）幂等；同一 aggregate 的事件顺序由 key 分区保证（单分区 topic 起步，后续按吞吐调整）。
- 保留：outbox 已发布 7 天清理；Kafka 主题保留 7 天；审计 topic 保留 30 天（磁盘预算内）。

## 7. 抢购（防超卖）

- 真相源：MySQL 条件更新 `UPDATE fs_activities SET sold = sold + 1, version = version + 1 WHERE id=? AND status='ACTIVE' AND sold < quota AND starts_at<=now AND ends_at>now`；影响行数为 0 即失败，不依赖 Redis 计数。
- 用户维度：`fs_user_quotas` 条件更新 `used < per_user_limit` + `fs_allocations UNIQUE(activity_id,user_id,order_id)`；重复请求按幂等键返回原订单。默认 `per_user_limit=1`，配置可调。
- 释放：订单关闭/超时将 allocation 置 `RELEASED`、`sold-1`、`used-1`，全部条件更新且幂等；已支付订单不释放。
- Redis 只做两件事：活动状态/剩余量缓存（短 TTL，容忍滞后）与滑动窗口限流（用户/IP）。缓存不参与扣减，避免缓存与 DB 不一致导致超卖或补偿逻辑。
- 请求路径：JWT → 幂等键 → 限流 → 条件扣减 + 建单（同事务）→ 返回订单；支付与入账走正常订单流程。
- 并发验收：200 线程抢 5 名额，恰好 5 单成功、无负库存、每用户至多 1 单；失败响应统一 `SOLD_OUT` / `LIMIT_REACHED` / `NOT_ACTIVE`。

## 8. 额度与用量

### 8.1 预留（quota-gateway → commerce-core，HMAC）
- 触发点：`POST /api/harness/sessions/{id}/messages`。网关要求 body 携带 `clientMessageId`（Python 已支持，`app/routes.py:25`），缺失返回 400 `CLIENT_MESSAGE_ID_REQUIRED`；幂等键 `reserve:{user_id}:{session_id}:{clientMessageId}`，重试返回同一预留。
- 请求：`{user_id, session_id, client_message_id, job_type, estimate_credits}`；core 校验余额并冻结，返回 `{reservation_no, reserved_credits, expires_at}`。
- 预估：`min(available, quota.reserve_estimate)`，配置化；不足返回 402 `INSUFFICIENT_CREDITS`。
- 失败语义：预留失败则不转发请求；转发失败则网关调用释放。
- 计费入口清单：`POST /api/harness/sessions/{id}/messages`（chat）、`POST /api/books/{id}/knowledge/select-prior|consolidate|eval`（knowledge，按 job id 预留）、`POST /api/harness/sessions/{id}/subagents/prompt`（subagent）。上传后异步 `build_profile` 采用后付计量：Python 以 `job_type=profile`、`reservation_no=postpaid:{job_id}` 上报，core 直接扣可用余额；余额不足只记 `unbilled_credits`，不阻塞解析。

### 8.2 结算（python-ai → commerce-core，HMAC，契约扩展 C1）
- `POST /internal/quota/usages`，success / cancelled / error 三路都必须上报；**每次预留只接受一条聚合 usage**（一轮内多次 LLM 调用在这条里汇总），`idempotency_key = usage:{reservation_no}`，重复上报同键幂等。
- 换算：按 `qt_pricing_rules` 将 usage 折算 credits（向上取整），写 `actual_credits`；`actual > reserved` 时按 `reserved` 结算，超出记 `unbilled_credits`。
- 迟到与乱序：先到先结算；过期后到达只记 usage 并告警，不再二次扣款。
- 无上报兜底：`quota.reservation_ttl`（默认 30 分钟）到期释放，防永久冻结。

### 8.3 释放
- 只在“不可能产生用量”时释放：`/messages` 转发失败、上游在 accepted 之前返回 4xx/5xx、网关在预留后自身异常；网关调用 `POST /internal/quota/reservations/{no}/release`（幂等）。
- 用户取消（HTTP `/cancel` 或 mux cancel）**不立即释放**：等待 C1 的 `cancelled` 聚合上报按实际用量结算；超过 `quota.reservation_ttl` 未上报才置 `EXPIRED` 释放。连接中断同理按 TTL 释放。
- commerce-core 内部同一预留只能进入一个终态；释放/过期后的迟到 usage 按 §5.5 处理。

## 9. 跨语言契约

### C0 已有基线（不可改）
- HMAC 头：`X-Bookfriend-Timestamp`（unix 秒）、`X-Bookfriend-Nonce`（≥16 字符）、`X-Bookfriend-Signature`；canonical `METHOD\nTARGET\nTIMESTAMP\nNONCE\nSHA256(body)`，**TARGET = path + "?" + 原始 query（不排序、不归一化；无 query 不带 ?）**（`src/bookfriend/internal_auth.py:30-42,163-164`）；HMAC-SHA256 hex 小写；±300 秒；nonce 窗口内不可复用（Python 当前进程内去重，多实例前需共享）；密钥 `BOOKFRIEND_INTERNAL_AUTH_SECRET`，未设置时 Python 侧直通。
- WebSocket 升级：按 `GET\n/api/remote.mux?<原始 query>\nTS\nNONCE\nSHA256("")` 签名，签名头放在握手请求上；验签失败 Python 以 1008 关闭（`internal_auth.py:129-147`）。网关透传 query 时不得重排序或重编码。
- 绳测试 canonical 示例（共享 test secret）：
  - `GET\n/api/harness/sessions/s1/pages?streamId=x&generation=2&afterSeq=5\n1750000000\n0123456789abcdef\nSHA256("")`
  - `POST\n/api/harness/sessions/s1/messages\n1750000001\nfedcba9876543210\nSHA256(<raw body bytes>)`
  - 签名值由 `foundation-contract` 生成并在 Java/Python 两端校验；query 顺序与空 body 必须有反例。
- 语料：`manifest.json` + `NNN_<title>.txt`；行号 1-based；引用 `(book_id, chapter_seq, line)`；Java 只存文件，不解析。
- 错误体：Python 现状只有 `{detail}`（`internal_auth.py:176`、`app/routes.py:24` 等），不是 `{code,message,detail,request_id}`；统一错误体由网关包装（C5），前端解析在垂直侧切换。
- 请求 ID：透传 `X-Request-Id`，缺失则生成；进入日志、错误体、审计。

### C1 用量上报（扩展，Python 垂直侧实现）
`POST /internal/quota/usages`（HMAC）。Body：
```json
{"reservation_no":"r-...","outcome":"success|cancelled|error",
 "prompt_tokens":0,"completion_tokens":0,"reasoning_tokens":0,
 "cached_tokens":0,"cache_miss_tokens":0,"llm_calls":0,"tool_calls":0,"web_calls":0,
 "job_type":"chat|knowledge|profile|probe|eval","occurred_at":"ISO-8601"}
```
三路（成功/取消/失败）都必须发；`Idempotency-Key: usage:{reservation_no}`（每次预留一条聚合记录，后付任务用 `postpaid:{job_id}`）。core 幂等接收并返回结算结果。网关转发 `/messages` 时向 body 注入 `reservation_no`；当前 Python 会忽略未知字段（`app/routes.py:21` 读 `text/clientMessageId`），垂直侧读取并在上报时回传。合并前 Python 必须实现上报，否则额度只能到期释放，计费不闭环（P5/P7 Gate 项）。

### C2 租户上下文与归属（扩展，Python 垂直侧实现）
- quota-gateway 校验浏览器 JWT 后，向上游注入 `X-Btxt-Context`：payload `{sub, exp}` 的 base64url + `X-Btxt-Context-Signature = HMAC-SHA256(secret, base64payload)`；TTL 60 秒，逐请求/逐握手签发。
- 归属由 commerce-core 做权威：`cat_books.owner_user_id`；`cat_session_owners(session_id, book_id, user_id)` 映射表由网关在 `POST /api/harness/books/{book_id}/sessions` 成功后按响应 `{id}` 登记，删除时同步移除；所有 `/api/harness/sessions/**`、`/api/books/**` 请求在网关先查 core 归属（HMAC 内部接口），不属于当前用户直接 404。
- Python 在垂直侧必须校验 `X-Btxt-Context` 并据 sub 隔离会话/书；列表接口（`GET /api/books`、book sessions 列表）必须按 sub 过滤；未实现即视为越权漏洞，P7 阻断（防御纵深，不以网关单点为唯一控制）。多用户注册在 Python 侧完成隔离前保持关闭（生产 profile 开关）。
- WS 握手由网关服务端注入上下文（浏览器无法设置自定义头；浏览器只持有 HttpOnly Cookie 或一次性 ticket）。ticket 一次性、绑定 user+session、60 秒有效；**单条 WS 连接生命周期上限 30 分钟**，到期由网关关闭，重连重新鉴权；权限变更/禁用在下一次握手生效。
- mux 首帧：网关只解析首个 `open` 帧取出 `sessionId` 做归属校验（查 `cat_session_owners`），不通过直接断开；通过后其余帧原样透传（C4 不放宽）。
- 存量数据：迁移脚本把无主书/会话归属到部署时指定的管理员账号，之后 owner 列不得为空；Python 侧 principal 恒为 `owner` 的现状由 C2 扩展替换（P7 Gate）。

### C3 书库导入（扩展，Python 垂直侧实现）
- `POST /internal/books/import`（HMAC）：`{upload_id, book_id, storage_path, sha256, title, owner_user_id}` → `{job_id}`；Python 解析、切章、建索引，写回 `book.fingerprint`。
- 状态查询沿用 Python 知识任务模式（`GET .../jobs/{id}`）；完成后 core 把 `cat_books.status` 置 `READY`。Java 不解析语料。

### C4 AI 流透传（V1 D-04 基线）
- 浏览器传输是单 WebSocket mux（`/api/remote.mux`，帧 `open/item/end/cancel`，generation、seq repair），**不是 SSE**；当前 `src/` 内已无 SSE 端点，只有上游模型适配器的流式解析。
- quota-gateway 必须逐帧透传：不缓冲、不聚合、不改帧序、不合并心跳；WS 升级仅校验鉴权与归属，不做业务解析（额度预留发生在 `POST .../messages`）。
- 验收：慢速上游下逐帧到达时间差 < 500ms；重连 generation 语义不被破坏；断连时向上游发送关闭；30 分钟连接上限主动关闭。

### C5 统一错误体（网关实现）
- 出口统一 `{code, message, detail, request_id}`；`detail` 保留 Python 原文。映射：400 `BAD_REQUEST`/`CLIENT_MESSAGE_ID_REQUIRED`、401 `UNAUTHORIZED`/`AUTH_FAILED`、402 `INSUFFICIENT_CREDITS`、403 `FORBIDDEN`、404 `NOT_FOUND`、409 `STATE_CONFLICT`/`SESSION_BUSY`、410 `USE_COMMERCE_UPLOAD`、413 `UPLOAD_TOO_LARGE`、422 `VALIDATION_FAILED`、429 `RATE_LIMITED`/`SOLD_OUT`、500 `INTERNAL`、502 `UPSTREAM_ERROR`、503 `UNAVAILABLE`、504 `UPSTREAM_TIMEOUT`。
- Python 非 JSON 或超时：网关生成对应 code；所有错误带 `X-Request-Id`。

## 10. 安全

- 密码：BCrypt cost 12；首次管理员 `must_change_password=true`，未改密前只允许改密接口；登录失败计数 + IP 限流。
- Refresh token：仅存 hash，轮换发放（旧 token 立即失效）；按 family 检测重放，检测到复用则撤销全 family；改密/禁用时撤销该用户全部 token。
- JWT：HS256，`iss=btxt`，`sub=user_id`，`roles`，access 15 分钟；刷新 7 天；密钥轮换用 `kid` 双密钥窗口。
- CSRF：SameSite=Lax Cookie + 双提交 token（REST 写操作必须带头）；WS 用一次性 ticket。
- HMAC：双端常量时间比较；nonce 在网关/core 用 Redis 去重 10 分钟；时钟偏移告警。**生产 profile 下 `BOOKFRIEND_INTERNAL_AUTH_SECRET` 缺失即启动失败**，禁止直通；网关未配置密钥不得调用 Python（dev 本地直通仅限 `local` profile）。Python 的 nonce 去重是进程内的，多实例部署前必须由垂直侧改为共享去重。
- 授权：`/commerce/**` 强制 JWT；管理员接口双重校验（角色 + 审计）；对象级授权在服务层（书/会话/订单归属），不信任前端 ID。
- 输入：Jakarta Validation；SQL 全参数化；上传类型/大小限制（80MB 上限，流式落盘），sha256 去重；文件名不参与路径拼接。
- 速率限制：登录/注册/抢购/额度预留四类，Redis 滑动窗口，超限 429。
- 机密：env/secret 文件注入，`.env` 不入库；日志与证据脱敏（Token/密码/签名原文不落）。

## 11. 可观测与审计

- Actuator：`/actuator/health/{liveness,readiness}` 内网；Prometheus 端点内网，可选 profile。
- 指标：HTTP 时延/错误率、订单各状态计数、`ledger_imbalance_total`、`recon_mismatch_total`、`flashsale_allocated_total`、`quota_reserved/settled/released_total`、outbox backlog、JVM/连接池。
- 日志：JSON 单行，字段 `ts, level, app, trace_id, request_id, user_id, action, latency_ms`；敏感字段脱敏。
- 审计：`@Audit` AOP 覆盖登录、下单、支付回调、退款、抢购、管理员改动、额度调整；`common_audit` 只追加，outbox 同步发 `audit` topic。
- 告警（文档化，Prometheus 规则）：对账不一致、账本不平衡、outbox 积压 > 5 分钟、抢购 sold>quota、额度结算缺口。

## 12. 部署拓扑（docker-compose）

| 服务 | 镜像 | 资源上限 | 数据卷 |
|---|---|---|---|
| mysql | mysql:8.4.13 | 1.5G | `mysql-data` |
| redis | redis:8.12.2 | 256M | `redis-data`（appendonly） |
| kafka | apache/kafka:4.4.0 | 1G（堆 512M） | `kafka-data` |
| commerce-core | 本地构建 | 1G（MaxRAMPercentage=60） | — |
| quota-gateway | 本地构建 | 512M | — |
| python-ai | 垂直侧镜像 | 1.5G | `uploads` 只读 + 自有数据卷 |
| prometheus（profile） | prom/prometheus | 512M | `prom-data` |

- 只有 quota-gateway 发布端口（默认 8080，生产 80/443）；其余仅内网。MySQL/Redis/Kafka 不映射宿主端口。
- 上传目录 `/data/uploads`：core 读写，python-ai 只读挂载。上传限制：multipart 80MB（`spring.servlet.multipart.max-file-size=80MB`、`max-request-size=81MB`）；网关仅对上传路径放宽请求体上限。WS 文本/二进制帧缓冲上限 4MB，超出断开并告警（mux item 必须分页小于该值）。
- 内存与构建：容器常驻上限合计约 6.3G，加 OS 约 7.3G；构建在服务器上串行执行（`mvn package` → `docker compose build` → `up -d`），禁止 `up --build` 并行构建；2G swap 兜底。
- 健康检查：各服务 healthcheck；`depends_on: condition: service_healthy`；quota-gateway 最后启动。
- 备份：`scripts/backup.sh`（mysqldump 单事务 + `uploads` + `python-data` 打包；Kafka 不备份，事件可由 outbox 重建）→ `/var/backups/btxt/YYYYMMDD/`，保留 7 天；`scripts/restore.sh` 到临时实例并跑对账；40G 盘下备份目录配额 8G，超限滚动。
- JVM：`-XX:MaxRAMPercentage=60 -XX:+ExitOnOutOfMemoryError`；容器日志走 Docker 50m×3。
- 时区 Asia/Shanghai；NTP 由宿主 chrony 保证（HMAC 时间窗依赖）。

## 13. CI 与测试

- GitHub Actions `foundation.yml`：
  - `build-test`：JDK 21，`mvn -B -ntp verify`（单元 + ArchUnit + Testcontainers 集成 + Flyway `validate`）；缓存 `~/.m2`；上传 surefire 报告。
  - `compose-smoke`：使用 `foundation-contract` 的 stub ai 服务（不依赖真实 Python）；镜像分步构建（`mvn package` → `docker compose build` → `up -d`），等 health，跑 `scripts/smoke.sh`（注册/登录/购买/支付回调/抢购/额度预留 + stub 上报/对账），失败上传 compose 日志。
  - `contract`：HMAC 向量（含 query 顺序、空 body、WS 握手）、错误体映射、usage 上报、WS mux 帧时序（stub Python：WireMock/本地 mock server）；**每个出站客户端一个 wire-level stub-server 测试**（禁止只 mock 接口）。
- 合并后追加 `cross-language`：真实 Python 容器 + 契约测试（P5/P7）。
- P6 追加 `deploy`：构建镜像 → 服务器 `docker compose up -d` → 冒烟 → 失败自动回滚到上一镜像 tag；服务器凭据走仓库 secret（需单独授权后启用）。
- 日志汇聚（可选 profile）：Loki + Promtail，7 天保留，纳入 40G 预算；不启用时用 Docker 日志轮转。
- 测试分层：领域单测（状态机/账本不变量）；IT（MySQL/Redis/Kafka Testcontainers）；并发反例（抢购 200 线程、重复回调、并发预留）；安全反例（篡改/重放/越时/越权）；对账检测（注入差异必须被发现）；mux 透传时序。
- 证据：CI 日志 + 本地 `docs/evidence/` 摘要；测试数与失败率入 STATE。
- 分支保护：`build-test` 与 `compose-smoke` 必过；合并前跑跨语言契约。

## 14. 非目标与开放参数

- 非目标：微服务拆分、真实支付渠道、多可用区、管理后台 UI（先 API + 测试）、Python 链路改造（基座分支内）。
- 开放（配置化，待拍板）：定价与 token 包规格；抢购折扣/名额/时间窗；退款窗口与规则；订单超时；限流阈值；`quota.reserve_estimate`；Kafka 保留期与分区数；合并后部署目标。

## 15. P2 出口与阶段映射

- 出口：本文经两轮独立评审 zero_blocking；C0–C5 均有示例与验收判据；ER/状态机/账本规则无 TBD；DECISIONS 记录本稿冻结与文档 SHA。
- P3 先行验证：Boot 4.2 + MyBatis 4.1 + springdoc 3.3 最小上下文；compose 基础服务健康；CI 骨架绿。
- P4 顺序：account → catalog → wallet → order → payment → quota → flashsale；每模块单测 + IT + 审计接入。
- P5：契约 stub 全绿后接真实 Python；C1–C3 由垂直侧实现并在合并 gate 验证。
- P6：并发反例、对账演练、备份恢复演练、告警规则、安全反例。
- P7：跨语言契约 + 两线 gate + worktree 合并。

## 16. 评审记录（2026-12-13）

### Round A（规格优先）处置

| # | 级别 | 发现（已核实） | 处置 |
|---|---|---|---|
| A1 | BLOCKER | HMAC canonical 的 target 是 `path?query` 原始串，WS 握手按 GET + 空 body 签名（`internal_auth.py:30-42,129-147,163-164`） | C0 改写为 `METHOD\nTARGET`，补 WS 规则与 canonical 示例 |
| A2 | BLOCKER | Python 仍有 `POST /api/books` 与 `replace` 整文件入内存解析（`server.py:534,571`），与“Java 只存文件”冲突 | §2 网关封禁两条路径（410 `USE_COMMERCE_UPLOAD`），上传只走 `/commerce/uploads` + C3 |
| A3 | BLOCKER | 负债账户余额符号写反 | §6.2 改为 `ΣC−ΣD`，并加 lot 一致性不变量 |
| A4 | BLOCKER | “扣回未消耗 credits”无法按订单计算（消费 txn 不引用订单） | 引入 `wlt_credit_lots`（§4.5），退款只对 `consumed=0` 且余额足够的 lot（§5.3） |
| A5 | MAJOR | outbox 引用悬空，无投递器/去重/顺序/DLQ | 新增 §6.4，补表字段与重放脚本 |
| A6 | MAJOR | `/messages` 无 turn_id，只有 `clientMessageId`（`app/routes.py:25,51`） | 预留幂等改用 `clientMessageId`，缺失 400 |
| A7 | MAJOR | usage 幂等键两种说法 | 统一 `usage:{reservation_no}`（每预留一条聚合） |
| A8 | MAJOR | 关单不释放 sold；限购 >1 与唯一键矛盾 | §5.4/§7 释放规则 + `fs_user_quotas` 条件更新 |
| A9 | MAJOR | `overdraft=cap` 与负余额约束矛盾 | 只保留 cap，超出记 `unbilled_credits`，不允许负余额 |
| A10 | MAJOR | `PAID→FULFILLED` 触发与失败语义缺失 | §5.1：支付事务写 `order.paid` outbox，履约消费者幂等入账，失败保持 PAID + DLQ |
| A11 | MAJOR | 错误体“基线”表述失实，无 status→code 映射 | C0 澄清 Python 只有 `detail`；新增 C5 映射表 |
| A12 | MAJOR | Python 无 book→owner，C2 不可实现 | core 权威归属 + `cat_session_owners` 登记 + 网关校验；Python 校验为合并 gate |
| A13 | MAJOR | “SSE 非浏览器出口”失实 | C4 改为：`src/` 已无 SSE 端点，只有上游模型流 |
| A14 | MAJOR | CI/部署/管理面缺口 | Flyway validate、每客户端 wire 测试、deploy+回滚、`must_change_password`、refresh 轮换/重放撤销、HMAC 生产 fail-fast |
| A15 | MINOR | 日志汇聚、job_type 枚举 | Loki 可选 profile；job_type 扩为 chat/knowledge/profile/probe/eval |

状态：A1–A15 已修入正文。

### Round B（对抗可行性）处置

| # | 级别 | 发现 | 处置 |
|---|---|---|---|
| B1 | BLOCKER | `reservation_no` 无通道进入 Python；usage 幂等键两种写法 | C1：网关向 `/messages` body 注入 `reservation_no`，垂直侧回传；幂等键统一 `usage:{reservation_no}`（A7） |
| B2 | BLOCKER | 取消即释放与 Python cancelled 上报冲突；断连无法释放 | §8.3 改为：仅转发失败/预接收失败释放；取消/断连等上报或 TTL 过期；迟到 usage 只记不扣 |
| B3 | BLOCKER | 订单无 REFUNDED、退款与履约可并发；支付/退款幂等键无唯一约束 | §4.3 加 `REFUNDED`；§4.4 加 `UNIQUE(user_id,idempotency_key)`、`UNIQUE(payment_id)`；§5.1 履约条件更新仅 `PAID`；§5.3 订单条件迁移 |
| B4 | BLOCKER | Python 无 owner、存量书无主、mux 首帧 sessionId 可越权 | C2：core 权威映射 + 网关登记/校验；首帧 `open` 解析 sessionId 授权；存量归管理员；Python 校验 P7 Gate |
| B5 | MAJOR | 对账恒等式对已退履约单恒 MISMATCH | §6.3 改为净额公式 + `Σ结算预留=Σusage` + 跨源 turn 数检查 |
| B6 | MAJOR | nonce 进程内去重、60s 上下文与长连不匹配 | C0/§10 标注单实例限制；C2 ticket 一次性绑定 + WS 30 分钟上限 |
| B7 | MAJOR | 计费入口遗漏；关单不回补名额 | §8.1 入口清单 + profile 后付；§5.4/§7 已加 `order.closed` 回补 |
| B8 | MAJOR | 无 Dockerfile、smoke 依赖真实 Python、内存/上传/帧限额、备份缺 Python 卷 | §12/§13：stub ai、分步构建、80MB multipart、4MB 帧、`python-data` 入备份 |
| B9 | MINOR | outbox 重放/去重、幂等键范围、帧表与向量 | §6.4 事件 id 去重与重放脚本；幂等键 NOT NULL；C0 canonical 示例 |

状态：A1–A15、B1–B9 已修入正文；聚焦复审发现的 2 处表定义不一致已修，达到 zero_blocking，P2 于 2026-12-13 冻结（SHA 见 `docs/DECISIONS.md` V2-D05）。
