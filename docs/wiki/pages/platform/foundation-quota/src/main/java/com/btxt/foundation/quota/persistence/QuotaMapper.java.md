# platform/foundation-quota/src/main/java/com/btxt/foundation/quota/persistence/QuotaMapper.java

- sha256: 4de686c6726eb03aece6742a668a02f7ace1347955746f793d1661e9a5e76f46
- category: code
- loc: 105
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

额度模块 MyBatis 注解 Mapper：维护 `qt_reservations` 预留单与 `qt_usages` 用量表，提供插入、按单号/幂等键查询、过期扫描、结算/释放/迟到计费状态迁移与用量幂等计数。

## 关键实现

- `COLUMNS`（L15-L22）：预留单列别名，覆盖状态、usage_json、idempotency_key、expires_at、settled_at 等。
- `insert`（L24-L39）：初始 status 固定 `RESERVED`，actual/unbilled 置 0，usage_json 为 NULL，created/updated 同用 now。
- `findByNo`/`findByKey`（L41-L45）：按 `reservation_no` 与 `idempotency_key` 单行查询。
- `findExpired`（L47-L52）：`status='RESERVED' AND expires_at <= now` 按 id 升序 limit 条。
- `markSettled`（L54-L62）：仅 `status='RESERVED'` 时写 SETTLED、actual/unbilled/usage_json/settled_at，返回行数供 CAS 判定。
- `markReleased`（L64-L70）：状态置为调用方传入值（RELEASED/EXPIRED），同样带 `RESERVED` 前置。
- `addLateUnbilled`（L72-L79）：仅对 `RELEASED`/`EXPIRED` 单累加 unbilled 并覆盖 usage_json。
- `insertUsage`（L81-L101）：写 `qt_usages` 全量 token/调用计数与 reported_at、幂等键。
- `countUsageByKey`（L103-L104）：按幂等键计数实现用量重放检测。

## 依赖与契约

纯注解 SQL，依赖表结构 `qt_reservations`、`qt_usages`；由 `QuotaService` 调用。状态机契约：RESERVED→SETTLED 或 RESERVED→RELEASED/EXPIRED，迟到用量只挂在释放/过期单上。

## 风险与边界

- 幂等语义依赖 `idempotency_key` 上的唯一约束；DDL 见 `V7__quota.sql`（`uk_qt_reservations_idem` / `uk_qt_usages_idem`，已核对）。
- 所有条件更新均以影响行数表达 CAS，调用方必须检查返回值；误用会静默丢失更新。
- `findExpired` 未加锁（无 FOR UPDATE），并发轮询实例可能取到同一批单据，靠 `markReleased` 条件更新兜底去重。
