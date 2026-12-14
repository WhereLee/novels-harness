# platform/foundation-account/src/main/java/com/btxt/foundation/account/service/RefreshTokenService.java

- sha256: 2730cdfc90dfb95dce506f344e0e44877506c93cefa190f9da0e4805c63edab1
- category: code
- loc: 98
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

刷新令牌服务：以 32 字节随机串为 token、库中只存 SHA-256 哈希；首次签发创建 family，轮换时旧 token 一次性作废并写入替代关系，检测到已吊销 token 复用则整族吊销；支持按用户全量吊销。

## 关键实现

- 常量（L20-L21）：TTL 7 天、token 32 字节。
- `issue`（L32-L34）：新 UUID family 调 `issueInFamily`。
- `rotate`（L36-L62）：`@Transactional(noRollbackFor = TokenReuseException.class)`（L36），保证复用检测时的整族吊销在抛异常后仍持久化。
- 复用与过期（L38-L49）：哈希查不到→认证失败；`revokedAt != null` 时先 `revokeFamily` 再抛 `TokenReuseException`（L43-L46）；过期→认证失败。
- 轮换 CAS（L51-L57）：`revokeIfActive(current.id, nextId, now)` 影响 0 行说明并发复用，同样整族吊销并抛复用异常。
- 新 token（L58-L61）：同 family、新哈希、`now+TTL` 插入，返回 `Rotation(userId, raw, expiresAt)`。
- `revokeAll`（L64-L67）；`hash`（L78-L85）SHA-256 hex；`randomToken`（L87-L91）SecureRandom + Base64URL 无填充。

## 依赖与契约

依赖 `RefreshTokenMapper`（acct_refresh_tokens：insert/findByHash/revokeIfActive/revokeFamily/revokeAllByUser）、`Clock`。与 `AuthController` 契约：raw token 只存客户端，服务端仅哈希；`AuthController` 登录/注册走 `issue`，刷新走 `rotate`。

## 风险与边界

- `noRollbackFor`（L36）是复用检测持久化的关键，若被移除整族吊销将随异常回滚失效。
- UA/IP 哈希仅落库记录（L59-L60），轮换时不比对，未做设备指纹约束。
- 未见过期行清理逻辑，表随轮换持续增长。
