# platform/foundation-account/src/main/java/com/btxt/foundation/account/persistence/RefreshTokenMapper.java

- sha256: 62f44678f785f8172d725e6cb87739acd79b692bfb8b338d6c326cb639198f6a
- category: code
- loc: 53
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

刷新令牌 MyBatis 注解 Mapper：维护 `acct_refresh_tokens`，支持按哈希插入/查询、单条 CAS 吊销（带替代 id）、按 family 整族吊销与按用户全量吊销。

## 关键实现

- `insert`（L13-L27）：写入 id(UUID)/userId/familyId/tokenHash/expiresAt/uaHash/ipHash/createdAt，主键为客户端生成的字符串 id。
- `findByHash`（L29-L36）：按 token_hash 取行，含 revokedAt/replacedBy，供轮换判定。
- `revokeIfActive`（L38-L46）：`WHERE id=? AND revoked_at IS NULL` 置吊销时间与 `replaced_by`，返回行数即轮换 CAS 结果。
- `revokeFamily`（L48-L49）：同一 family_id 下所有未吊销行一次性吊销。
- `revokeAllByUser`（L51-L52）：按 user_id 全量吊销，用于改密/登出。

## 依赖与契约

依赖表 `acct_refresh_tokens`；由 `RefreshTokenService`（insert/findByHash/revokeIfActive/revokeFamily/revokeAllByUser）调用。不变量：token 只存 SHA-256 哈希；轮换后旧行必带 `replaced_by` 指向新 id。

## 风险与边界

- 所有吊销都是幂等式条件更新，但无清理任务删除过期/吊销行，表持续增长。
- `findByHash` 依赖 `token_hash` 唯一索引（本文件无 DDL 证据），重复哈希会产生多行异常。
- `revokeFamily` 与 `revokeIfActive` 在同一事务交错时，依赖 CAS 行数判断并发轮换，家族吊销范围不可回滚（配合 noRollbackFor 设计，见 RefreshTokenService L36）。
