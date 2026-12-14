# platform/foundation-flashsale/src/main/java/com/btxt/foundation/flashsale/domain/Allocation.java

- sha256: 5673161726f3128e7db3f6e4ce19f93d093053b6aeb8f003dc3ef2bf75396a05
- category: code
- loc: 4
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

抢购名额分配的读模型：以 `record` 表达一条分配记录的 id、活动、用户、订单与状态，用于按订单回溯某次抢购占用的名额。

## 关键实现

- 结构（L3）：`record Allocation(long id, long activityId, long userId, long orderId, String status)`，单行声明全部组件。
- 业务三元组（L3）：`activityId`、`userId`、`orderId` 共同定位一次分配，粒度到订单。
- 状态（L3）：`status` 为 `String` 而非枚举，取值 `ACTIVE`/`RELEASED` 由 `AllocationMapper` 的 SQL 字面量决定（插入写 `'ACTIVE'`、释放置 `'RELEASED'`）。
- 无时间字段：创建/更新时间虽存在于表（`created_at`/`updated_at`），但未进入本模型。

## 依赖与契约

仅依赖 `long` 与 `String`。由 `AllocationMapper.findByOrderId(orderId)` 返回（该 SQL 只取 5 列，与本记录字段数一致）。释放流程调用 `markReleased(orderId, now)` 后，本记录的 `status` 才会反映为 `RELEASED`；与 `UserQuotaMapper.releaseUsed` 配合回退用户已用配额。

## 风险与边界

- `status` 为裸字符串，无枚举约束，拼写差异不会被编译器发现。
- 缺少活动整体余量信息（`Activity.quota/sold`），单凭本记录无法判断名额是否已释放到活动层面。
- 无时间戳，分配与释放的时间点只能查表，本模型无法用于对时分析。
- 未发现显式安全风险。
