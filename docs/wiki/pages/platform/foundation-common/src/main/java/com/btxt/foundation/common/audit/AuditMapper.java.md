# platform/foundation-common/src/main/java/com/btxt/foundation/common/audit/AuditMapper.java

- sha256: 96da87402c8979638cf0608702f89d53ce14bea713d449dfd371bc0379dc74a0
- category: code
- loc: 27
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

审计表 `common_audit` 的注解映射：按动作统计条数，以及插入一条审计记录（操作者、动作、目标、请求 id、详情 JSON、时间）。

## 关键实现

- `countByAction`（L12-L13）：`SELECT COUNT(*) FROM common_audit WHERE action = ?`，按动作名聚合计数。
- `insert`（L15-L22）：显式列出 11 个目标列：`actor_type, actor_id, action, target_type, target_id, request_id, ip_hash, before_hash, after_hash, detail_json, created_at`。
- 写死 NULL 的三列（L20-L21）：`ip_hash`、`before_hash`、`after_hash` 在 VALUES 中恒为 NULL，不接受参数。
- 实参（L23-L26）：8 个 `@Param`，时间由调用方以 `LocalDateTime` 传入。

## 依赖与契约

表 `common_audit` 需包含上述 11 列且 `ip_hash/before_hash/after_hash` 可为 NULL。唯一调用方是 `AuditService.append`（同包），由它补齐 `requestId` 与 `now`。`@Mapper` 由 `MyBatisConfig` 的注解扫描注册，不依赖 XML。

## 风险与边界

- 三列哈希字段被 SQL 固定为 NULL：即使后续需要 IP 摘要或前后值留痕，也必须先改本方法签名与语句，当前实现无法记录。
- `detail_json` 无长度与 JSON 合法性约束，超长或非法内容交由数据库决定是否失败。
- `countByAction` 为全表条件计数，无时间范围与索引提示，审计表长大后统计变慢。
- 无按目标/操作者的查询方法，审计的取证检索能力在本接口内缺失。
