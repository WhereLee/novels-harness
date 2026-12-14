# platform/foundation-flashsale/src/main/java/com/btxt/foundation/flashsale/domain/Activity.java

- sha256: a1a571d49dad17215284a164dc11f3329eabe819d547366622a1f24b411abeff
- category: code
- loc: 8
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

抢购活动的领域读模型：以 `record` 表达活动 id、目标商品、名称、折扣基点、总名额、已售数、单用户限购、起止时间、状态与乐观锁版本。

## 关键实现

- 标识与目标（L5）：`id`、`productId`、`name`，一个活动绑定一个商品。
- 价格与库存（L5-L6）：`discountBp`（基点表示的折扣，如 8500 表示八五折）、`quota`（总名额）、`sold`（已售，与 quota 共同决定余量）。
- 限购（L6）：`perUserLimit`（每用户最多购买数），与 `UserQuotaMapper.incrementIfBelow` 的 `limit` 形参对应。
- 时间窗（L6）：`startsAt`、`endsAt`，均为 `LocalDateTime`，供状态任务判定 `activateDue`/`endDue`。
- 状态与并发（L7）：`status` 为 `String`（非枚举，取值由状态任务写 `ACTIVE`/结束态等，本文件不列举）、`version` 乐观锁。

## 依赖与契约

依赖 `java.time.LocalDateTime`。被 `FlashSaleService` 读取并在抢购时校验时间窗与余量；`status` 的字符串取值由 `ActivityMapper` 的 SQL（`activateDue`/`endDue`）决定，本记录不约束。余量 `quota - sold` 未提供方法，需调用方自行计算；`AllocationMapper` 以 `activity_id` 关联本活动。

## 风险与边界

- `status` 使用裸字符串，活动状态集合与迁移在代码中无处枚举，拼写错误不会被编译器发现。
- `sold` 与 `quota` 的一致性无约束，`sold > quota` 时除余量为负外不会报错。
- `discountBp` 的合法区间（0-10000）与 `perUserLimit` 的正数性均无校验。
- 未发现显式安全风险。
