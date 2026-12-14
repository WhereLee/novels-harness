# platform/foundation-account/src/main/java/com/btxt/foundation/account/persistence/RefreshTokenRow.java

- sha256: 6e8c6f97f9a74361b21fabff6e882067fab4f47d699dc582bd548496cee5a9d9
- category: code
- loc: 16
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

刷新令牌的持久化行模型：以 `record` 表达某条刷新令牌的 id、所属用户、令牌族、令牌散列、到期时间、撤销时间、替代者与 UA/IP 摘要。

## 关键实现

- 标识（L6-L8）：`id`（字符串主键）、`userId`、`familyId`（令牌族，用于重放时整族撤销）。
- 凭据（L9）：`tokenHash`，只存散列，不存明文令牌。
- 生命周期（L10-L11）：`expiresAt`（到期）、`revokedAt`（撤销时间，可空表示未撤销）。
- 轮换链（L12）：`replacedBy`，指向轮换后的新令牌 id，形成可追溯的替换链。
- 设备指纹（L13-L14）：`uaHash`、`ipHash`，均为散列而非原文。
- 时间（L15）：`createdAt`。

## 依赖与契约

依赖 `java.time.LocalDateTime`。被账号持久层（`RefreshTokenMapper` 之类，不在本文件）读写；`TokenReuseException` 的固定文案"已撤销整个令牌族"对应 `familyId` 维度的批量撤销语义。字段为字符串主键意味着 id 由应用侧生成，而非数据库自增。

## 风险与边界

- `revokedAt` 与 `replacedBy` 的空值组合存在多种未约束状态（已撤销但无替代、有替代但未撤销），合法性依赖服务层。
- 仅保存散列，无法从行反查明文令牌，排查问题只能依赖 id/familyId。
- 无 `version` 字段，并发轮换依赖条件更新（不在本文件），否则可能出现同族双活。
- 未发现显式风险（除状态组合未受约束）。
