# platform/foundation-flashsale/src/main/java/com/btxt/foundation/flashsale/service/FlashSaleService.java

- sha256: 5052f2a69c9e2fc10088bc4fe4a28f8582a4b5aa7e13bfe48363dccb6d7b4b5d
- category: code
- loc: 144
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

秒杀领域服务：活动创建/查询/状态轮转（SCHEDULED→ACTIVE→ENDED）、抢购下单（售罄 CAS + 每人限购 + 折扣定价）、按订单反查配额记录；V2-D09 起首次购买时把每用户限购写入 `limit_snapshot`，后续限购判断以快照为准。

## 关键实现

- 活动创建（L47-L70）：名称/折扣 bp/名额/时间窗/商品存在性五组校验；状态按当前时间判定 ACTIVE 或 SCHEDULED（L66）；插入后 `lastInsertId` 回查返回。
- `listActive`（L72-L74）/`get`（L76-L82）：后者缺失抛 `ActivityNotFoundException`。
- `purchase`（L84-L116）：幂等键校验（≤64）与 `orders.findByUserAndKey` 幂等（L86-L92）；活动必须 ACTIVE 且当前时间在窗内（L95-L98）；`activities.trySell` CAS 扣总名额，失败抛 SoldOut（L99-L101）；`useUserQuota` 用 `activity.perUserLimit()` 判限购（L102-L104）；商品须存在（L105-L108）；单价 `max(1, priceCents×(10000-discountBp)/10000)`（L109）；`orders.createAtPrice(..., 1, unitPrice)` 以覆盖单价建单（L110）；写 `fs_allocations`（L111）、计数与 `FLASHSALE_PURCHASE` 审计（L112-L114）。
- `useUserQuota`（L118-L128）：`incrementIfBelow(activityId, userId, limit, now)` 命中即通过；未命中先 `insertInitial(activityId, userId, limit, now)`（V2-D09：新签名把 limit 作为 `limit_snapshot` 一并落库），`DuplicateKeyException` 竞态时再试一次 `incrementIfBelow`。
- `activateDue`/`endDue`（L130-L138）：按当前时间批量轮转活动状态。
- `allocationForOrder`（L140-L142）：供订单侧反查秒杀来源。

## 依赖与契约

依赖 `ActivityMapper`/`AllocationMapper`/`UserQuotaMapper`（fs_* 三表）、`ProductService.findActive`、`OrderService.createAtPrice`（跳过价格校验的受信入口）、`AuditService`、`MeterRegistry`、`Clock`。限购语义契约：`fs_user_quotas.limit_snapshot` 在首次购买时固化当时 `per_user_limit`，之后活动方调大限购不影响已购买用户（调小同样不影响），mapper 的 `IF(limit_snapshot > 0, limit_snapshot, #{limit})` 是唯一判断点。

## 风险与边界

- `limit_snapshot` 只在 `insertInitial` 写入一次：活动限购调整仅对"尚未买过的新用户"生效，已建行用户永远按旧快照判限（显式业务选择）。
- 快照为 0 的历史行（迁移前数据）回落到当前活动 limit（`IF(limit_snapshot > 0, ...)` 的兜底分支），行为与旧版一致。
- `purchase` 中 trySell 与限购成功后若商品下架，会抛异常整体回滚，总名额 CAS 也随之回滚；未发现其他显式风险。
