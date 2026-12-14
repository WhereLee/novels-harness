# platform/foundation-catalog/src/main/java/com/btxt/foundation/catalog/persistence/SessionOwner.java

- sha256: 900745967fc369e947d0d37405fd4441719103749a98f647816f8433b3b7f51d
- category: code
- loc: 6
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

会话归属的持久化行模型：以 `record` 表达"会话 id → 书 id → 用户 id"的绑定关系及创建时间，是 `cat_session_owners` 单行的内存表示。

## 关键实现

- 结构（L5）：`record SessionOwner(String sessionId, long bookId, long userId, LocalDateTime createdAt)`。
- `sessionId`（L5）：字符串主键语义（对应 `findBySession` 的查询条件），由外部生成而非自增。
- `bookId`/`userId`（L5）：均为 long，表示该会话绑定的书与所有者。
- `createdAt`（L5）：创建时间，映射自 `created_at AS createdAt`，本记录不含更新或撤销时间。

## 依赖与契约

依赖 `java.time.LocalDateTime`。与 `SessionOwnerMapper` 一一对应：`insert(sessionId, bookId, userId, now)`、`findBySession`、`deleteOwned(sessionId, userId)`。注意该记录位于 `persistence` 包而非 `domain` 包，说明它被视为纯映射行而非领域对象；`CatalogExceptions.SessionOwnerConflictException` 对应插入时的唯一冲突。

## 风险与边界

- 无状态/时间字段表达"已解绑"，解绑即物理删除，历史归属不可追溯。
- `sessionId` 为字符串且由外部生成，格式与唯一性不由本类型保证。
- 只有创建时间，无法得知归属变更历史，审计依赖其他表（如 `common_audit`）。
- 未发现显式安全风险。
