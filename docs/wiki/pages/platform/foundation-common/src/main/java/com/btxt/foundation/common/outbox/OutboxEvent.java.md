# platform/foundation-common/src/main/java/com/btxt/foundation/common/outbox/OutboxEvent.java

- sha256: 0d6a4afd79b1f1f83c266fe994dae3e14e31beebe89b6b329d464e7c71746c48
- category: code
- loc: 14
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

事务性发件箱事件的读模型：以 `record` 表达事件 id、聚合类型/聚合 id、事件类型、载荷 JSON、投递状态、尝试次数与下次尝试时间。

## 关键实现

- 标识（L6）：`id`，发件箱主键，隐含自增或外部生成（本文件未约束）。
- 聚合定位（L7-L8）：`aggregateType`、`aggregateId`，用于按业务聚合排序/分组投递。
- 事件内容（L9-L10）：`eventType`（字符串事件名）、`payloadJson`（裸 JSON 字符串，无类型）。
- 投递控制（L11-L13）：`status`（字符串状态，取值集合不在本文件）、`attempts`（已尝试次数）、`nextAttemptAt`（下次可投递时间，用于退避）。

## 依赖与契约

依赖 `java.time.LocalDateTime`。与 `OutboxWriter.append(aggregateType, aggregateId, eventType, payloadJson, now)` 写入侧对应；状态字段为裸字符串而非枚举，说明投递器按约定值（如待投递/已投递/失败）自行解释。`attempts` 与 `nextAttemptAt` 共同构成重试契约，具体退避算法不在本文件。

## 风险与边界

- `status` 无枚举约束，写入侧与投递侧需靠约定保持一致，拼写差异会导致事件永久滞留。
- `payloadJson` 无 schema 版本字段，载荷结构演进后无法识别旧事件格式。
- 无 `createdAt` 字段，事件生成时间只能借助 `nextAttemptAt` 或数据库默认值推断。
- 未发现显式安全风险。
