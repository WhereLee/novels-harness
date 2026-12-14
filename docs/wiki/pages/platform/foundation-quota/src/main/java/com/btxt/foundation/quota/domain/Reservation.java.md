# platform/foundation-quota/src/main/java/com/btxt/foundation/quota/domain/Reservation.java

- sha256: 9027aa69c45f8bd842b62f4ab2dab00aa8d7978325a541923239c612a97d2022
- category: code
- loc: 10
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

额度预留的领域读模型：记录一次推理/任务调用的预留凭据、关联会话与客户端消息、预留/实际/未计费额度、状态、用量 JSON、幂等键与生命时间。

## 关键实现

- 标识与归属（L5-L6）：`id`、`reservationNo`（对外预留号）、`userId`、`sessionId`。
- 幂等与去重（L6）：`clientMessageId` 单独成字段，说明按客户端消息 id 去重；`idempotencyKey`（L8）为另一维幂等键。
- 任务维度（L6-L7）：`jobType`（字符串，任务类型）、`reservedCredits`（预扣额度）。
- 结算（L7）：`actualCredits`（实际消耗）、`unbilledCredits`（未计费差额），三者均为 long，允许在结算时改写。
- 状态与用量（L8）：`status` 字符串（取值不在本文件）、`usageJson`（用量明细，裸 JSON）。
- 时间（L8-L9）：`expiresAt`（预留过期）、`settledAt`（结算时间，可空）、`createdAt`。

## 依赖与契约

依赖 `java.time.LocalDateTime`。被额度预留/结算服务读写，对应表 `qt_reservations`；异常 `QuotaExceptions.ReservationNotFoundException` 与本模型配对。三个额度字段的非负与守恒关系（`reservedCredits = actualCredits + unbilledCredits` 等）由服务层保证，本类型不校验。

## 风险与边界

- `status` 为裸字符串，预留/结算/过期/取消等状态集合完全外置，拼写或迁移错误无编译期保护。
- `expiresAt` 与 `settledAt` 均为可空，未结算且已过期的记录需要外部扫描任务处理，本文件不体现。
- `usageJson` 无结构约束，结算明细口径演进后历史数据无法校验。
- 未发现显式安全风险。
