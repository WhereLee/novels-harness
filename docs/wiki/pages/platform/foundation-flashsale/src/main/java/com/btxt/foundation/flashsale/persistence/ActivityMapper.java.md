# platform/foundation-flashsale/src/main/java/com/btxt/foundation/flashsale/persistence/ActivityMapper.java

- sha256: 67999e5b9d5861416391252fbe1419bd60788baadf69bee40f8f8f17b75f573d
- category: code
- loc: 76
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

秒杀活动 MyBatis 注解 Mapper：维护 `fs_activities`，提供插入、按 id/在售列表查询、按时间批量激活/结束，以及带库存与时间窗条件的原子扣减（trySell）与库存回退（releaseSold）。

## 关键实现

- `COLUMNS`（L15-L19）：含 productId、discountBp、quota、sold、perUserLimit、时间窗、status、version。
- `insert`（L21-L33）：sold 初始 0、version 0，status 由服务传入（ACTIVE/SCHEDULED）。
- `findById`（L38-L39）与 `listActive`（L41-L46）：后者条件 `status='ACTIVE' AND ends_at > now` 按 id 排序。
- `activateDue`（L48-L53）：SCHEDULED 且 `starts_at <= now < ends_at` → ACTIVE。
- `endDue`（L55-L60）：ACTIVE 且 `ends_at <= now` → ENDED。
- `trySell`（L62-L68）：`sold = sold + 1` 仅当 `status='ACTIVE' AND sold < quota` 且时间窗内，影响行数即抢购是否成功。
- `releaseSold`（L70-L75）：`sold = sold - 1` 仅当 `sold > 0`，无条件依赖外部 CAS 去重。

## 依赖与契约

纯注解 SQL，依赖表 `fs_activities`；由 `FlashSaleService`（insert/listActive/findById/trySell/activateDue/endDue）与 `FlashSaleReleaseService`（releaseSold）调用。全部写操作递增 version 并刷新 updated_at。

## 风险与边界

- `trySell` 原子性完全靠单条 UPDATE 条件（L65-L66），不依赖读取值，避免超卖。
- `releaseSold` 自身非幂等（L74 只保证不降为负），重复调用会多回库存，必须由分配表 markReleased 的 CAS 前置去重。
- 激活/结束批量更新无 limit 与分批，活动量大时单语句影响行数不可控。
