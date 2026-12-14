# platform/foundation-flashsale/src/main/java/com/btxt/foundation/flashsale/persistence/UserQuotaMapper.java

- sha256: bfaa2f25effb012022e857eb7a92751dc20dffd72a3b1dd4d3a4091bea9e8a30
- category: code
- loc: 36
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

秒杀每用户限购 MyBatis 注解 Mapper：维护 `fs_user_quotas`，提供首次购买初始化（带 `limit_snapshot`）、条件自增（按快照判限）与释放三个原子操作。

## 关键实现

- `insertInitial`（L12-L17）：插入 `(activity_id, user_id, used=1, limit_snapshot=#{limitSnapshot}, updated_at)`——V2-D09 起多一列快照，把首次购买时的 `per_user_limit` 固化下来，行级唯一性由 `(activity_id, user_id)` 数据库约束承担（`FlashSaleService` 捕获 DuplicateKeyException 竞态）。
- `incrementIfBelow`（L19-L26）：`SET used = used + 1`，WHERE 带 `used < IF(limit_snapshot > 0, limit_snapshot, #{limit})`——优先用行内快照判限，快照为 0（历史行/未写快照）时回落调用方传入的当前 limit；影响行数为 0 即已达限。
- `releaseUsed`（L28-L34）：`used - 1` 且 `used > 0` 条件更新，供秒杀订单超时关单后释放限购计数。

## 依赖与契约

依赖表 `fs_user_quotas`；由 `FlashSaleService.useUserQuota`（insertInitial/incrementIfBelow）与订单关闭后的释放服务（releaseUsed）调用。限购口径唯一：调用方传 `activity.perUserLimit()`，`limit_snapshot` 与 `#{limit}` 的选择逻辑完全在 SQL 内，服务层不做二次判断。

## 风险与边界

- 快照固化是单向的：活动限购后续调大/调小都不影响已建行用户，属显式业务选择；若产品预期"限购跟随活动实时值"，本实现与之相反。
- `releaseUsed` 不看 `limit_snapshot`，只要求 `used > 0`，重复释放由 `used > 0` 守卫防负数，但无幂等键，同一订单重复调用会多次释放。
- `incrementIfBelow` 的 IF 兜底分支意味着脏数据（快照 0）仍按当前活动限购买卖，不会拒绝服务；未发现其他显式风险。
