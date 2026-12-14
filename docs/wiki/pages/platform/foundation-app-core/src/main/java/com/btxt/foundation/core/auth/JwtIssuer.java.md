# platform/foundation-app-core/src/main/java/com/btxt/foundation/core/auth/JwtIssuer.java

- sha256: e6a4b74c3534c58ea02496adfda1baa25e954fd9e56bb7c648bd49d2b0417653
- category: code
- loc: 45
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

访问令牌签发器。把 `User` 聚合压缩成一组固定 claim（issuer、subject、签发/过期时间、username、roles、must_change_password），用 HS256 头部交给注入的 `JwtEncoder` 编码，返回令牌与有效期秒数。

## 关键实现

- 构造（L21-L25）：`JwtEncoder` + 配置键 `btxt.security.access-ttl-seconds`（默认 900）。
- `issue(User)`（L27-L41）：`now = Instant.now()`（L28）；`issuer="btxt"`、`subject=user.id()` 的十进制字符串（L30-L31）。
- 时效（L32-L33）：`issuedAt=now`、`expiresAt=now+ttlSeconds`，无 nbf、无 jti、无受众声明。
- 业务 claim（L34-L36）：`username`、`roles=List.of(user.role().name())`（单元素列表，强制包一层）、`must_change_password`。
- 签名（L38-L39）：`JwsHeader.with(MacAlgorithm.HS256)`，对称密钥，编码后取 `getTokenValue()`。
- `Issued`（L43-L44）：`token` 与 `expiresInSeconds`（回显配置值而非重算）。

## 依赖与契约

依赖 `User`（account 域，提供 `id/username/role/mustChangePassword`）与 Spring Security OAuth2 JWT 的 `JwtEncoder`/`JwsHeader`/`JwtClaimsSet`。subject 必须可被 `CurrentUser.id` 用 `Long.parseLong` 还原（同包 `CurrentUser`，L12）。`must_change_password` 是 `MustChangePasswordFilter` 的判定输入。密钥强度校验不在本文件。

## 风险与边界

- 使用 `Instant.now()` 而非注入 `Clock`，签发时间不可在测试中固定，时间漂移不可控。
- 仅支持单一角色：`roles` 恒为单元素，多角色模型需改本类，非配置可调。
- 令牌内容含 `username` 与角色，签发后角色变更不会即时生效，直至令牌过期。
- claim 命名混用下划线（`must_change_password`）与普通名，读取侧必须完全一致。
