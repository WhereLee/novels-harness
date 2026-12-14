# platform/foundation-flashsale/src/main/java/com/btxt/foundation/flashsale/service/FlashSaleService.java

- sha256: 48db5e50f065bf960524ac7726efe89b947a2c894342d5140a8a79be7e551bd0
- category: code
- loc: 143
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

秒杀活动服务：创建活动（含参数校验与初始状态推断）、查询活动、按活动下单（原子扣减库存与用户限购，生成指定单价订单并记录分配与审计）、到期激活/结束活动。

## 关键实现

- `create`（L47-L70）：名称非空 ≤100、折扣 0-10000bp、名额与限购为正、`startsAt < endsAt`、商品须 ACTIVE；状态按当前时间推断 ACTIVE 或 SCHEDULED（L66），插入后回读。
- `purchase`（L84-L116）：幂等键 ≤64 且按 `findByUserAndKey` 预检（L86-L91）；活动状态与时间窗二次校验（L95-L98）；`activities.trySell` 条件更新（sold<quota 且窗口内）扣库存，0 行即售罄（L99-L101）；`useUserQuota` 原子增限购，失败抛限购异常（L102-L104）；商品须仍 ACTIVE（L105-L108）。
- 单价计算（L109）：`max(1, priceCents*(10000-discountBp)/10000)` 整数除法，保证至少 1 分。
- 下单与分配（L110-L115）：`orders.createAtPrice(..., quantity=1)` 复用订单幂等键；插 `fs_allocations`、`flashsale_allocated_total` 计数、`AuditService.append` 记录 FLASHSALE_PURCHASE。
- `useUserQuota`（L118-L128）：先 `incrementIfBelow`；不存在记录时 `insertInitial`，`DuplicateKeyException` 竞态再尝试一次条件递增。
- `activateDue`/`endDue`（L130-L138）直通 Mapper 批量状态迁移；`allocationForOrder`（L140-L142）按订单查分配。

## 依赖与契约

依赖 `ActivityMapper`（fs_activities，trySell 原子条件更新）、`AllocationMapper`、`UserQuotaMapper`、`ProductService.findActive`、`OrderService.createAtPrice/findByUserAndKey`、`AuditService`、`MeterRegistry`、`Clock`。库存扣减、限购递增、订单创建与分配写入处于同一 `@Transactional`（L84），失败整体回滚。

## 风险与边界

- 库存与限购在订单创建前扣减，依赖同一事务回滚保证一致性；事务边界一旦被拆开会出现少卖/多占。
- 限购竞态兜底只重试一次条件递增（L125-L127），极端并发下仍可能拒绝合法请求。
- 折扣用整数 bp 与整数除法，存在向下取整的边界（L109），已用 max(1,..) 兜底最小金额。
