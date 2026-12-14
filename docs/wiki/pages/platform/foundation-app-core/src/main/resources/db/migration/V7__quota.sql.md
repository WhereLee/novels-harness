# platform/foundation-app-core/src/main/resources/db/migration/V7__quota.sql

- sha256: fbc352d43d0d715aed46dfffaf53737a4663b54924aac6814584dc753aef8960
- category: config
- loc: 61
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

配额域 Flyway 迁移：建计价规则表、预占表与用量上报表，并播种一条 `default/default` 计价规则，支撑「预占 → 上报用量 → 结算/释放」的 LLM 计费闭环。

## 关键实现

- `qt_pricing_rules`（L1-L12）：`provider`/`model` 各 VARCHAR(64)；四个单价列 `input/output/reasoning/cached_credits_per_k BIGINT`（L5-L8），单位是「每千 token 的 credits」；`effective_from DATETIME(3)`、`active BOOLEAN DEFAULT TRUE`、`created_at`。无唯一键与索引。
- 播种（L14-L18）：`('default','default',1,2,2,0,'2026-01-01 00:00:00',TRUE,'2026-01-01 00:00:00')`，即输入 1、输出 2、推理 2、缓存 0 credits/K。
- `qt_reservations`（L20-L41）：`reservation_no` 唯一（L37）、`idempotency_key VARCHAR(160)` 唯一（L38）；`session_id`、`client_message_id`、`job_type`；`reserved/actual/unbilled_credits`（L27-L29）；`status ENUM('RESERVED','SETTLED','RELEASED','EXPIRED')`（L30）；`usage_json VARCHAR(4000)` 可空；`expires_at` 非空、`settled_at` 可空；索引 `idx_qt_reservations_expiry (status, expires_at)`（L39）与 `idx_qt_reservations_user`（L40）。
- `qt_usages`（L43-L61）：`outcome ENUM('SUCCESS','CANCELLED','ERROR')`（L46）；八类用量计数（prompt/completion/reasoning/cached/cache_miss tokens、llm/tool/web calls）；`idempotency_key` 唯一（L59）；索引 `idx_qt_usages_reservation (reservation_no)`（L60）。

## 依赖与契约

`QuotaService` 读取 `btxt.quota.reserve-estimate`（500）与 `reservation-ttl-minutes`（30）计算 `reserved_credits` 与 `expires_at`，并按 `btxt.quota.expiry-poll-ms` 扫描 `idx_qt_reservations_expiry` 释放过期预占。预占/结算对钱包的扣减通过 foundation-wallet 完成（见 foundation-quota/pom.xml L19-L23）。`usage_json` 与 `qt_usages` 双轨记录：前者为结算原始报文，后者为可查询的结构化计数。

## 风险与边界

- 计价规则无 (provider, model, effective_from) 唯一约束，重叠生效区间的取用顺序由查询 SQL 决定，schema 不保证。
- 播种的生效时间为固定字面量 `2026-01-01`，早于该时间的用量行为未在 schema 中定义。
- `idempotency_key` 160 字符由应用拼接（通常含 session+client_message_id），超长直接失败；未发现其他显式风险。
