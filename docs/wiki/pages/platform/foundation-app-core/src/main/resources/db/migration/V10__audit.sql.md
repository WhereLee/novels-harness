# platform/foundation-app-core/src/main/resources/db/migration/V10__audit.sql

- sha256: 109a7f194f2168b6857e74f255dde140b82dc748568987a65c2044c1f10bce2c
- category: config
- loc: 16
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

审计域 Flyway 迁移：建 `common_audit` 单表，记录管理动作的行为主体、目标对象、请求关联与变更前后散列。

## 关键实现

- 主体（L3-L4）：`actor_type VARCHAR(16)`（如用户/系统/管理员的分类文本）、`actor_id BIGINT`。
- 动作与目标（L5-L7）：`action VARCHAR(64)`、`target_type VARCHAR(32)`、`target_id BIGINT`。
- 关联与隐私（L8-L10）：`request_id VARCHAR(64)` 可空、`ip_hash VARCHAR(64)` 可空（存散列不存明文 IP）、`before_hash`/`after_hash CHAR(64)` 可空（变更前/后内容散列，不存原文）。
- 明细（L12）：`detail_json VARCHAR(4000)` 可空。
- 索引（L14-L15）：`idx_common_audit_target (target_type, target_id)`、`idx_common_audit_actor (actor_id, created_at)`。

## 依赖与契约

本表只存散列与 JSON 明细，审计正文的取证需要另存原文或从业务表回溯，`before_hash`/`after_hash` 仅可用于比对一致性。`actor_type`/`action` 为自由文本，无枚举约束；`request_id` 与网关/核心的请求跟踪 id 对齐（长度 64）。只读审计：本迁移不含任何清理/归档语句，写入量随业务线性增长。

## 风险与边界

- `detail_json` 上限 4000 字符，大对象审计会被截断或写入失败，截断行为不在 schema。
- 无 `created_at` 以外的时间列、无分区，长期运行需外部归档策略。
- `before_hash`/`after_hash` 使用 CHAR(64) 暗示 SHA-256，算法不在 schema 固化，算法升级会造成历史行不可比；未发现其他显式风险。
