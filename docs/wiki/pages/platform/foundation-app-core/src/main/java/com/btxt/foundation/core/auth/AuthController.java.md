# platform/foundation-app-core/src/main/java/com/btxt/foundation/core/auth/AuthController.java

- sha256: dd4397e70d5768424ac25169d22c013df774bf076c719cf2b6e9e1e3803eaa05
- category: code
- loc: 140
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

认证 REST 接口：注册（可配置关闭）、登录、刷新令牌轮换、修改密码与登出。所有成功登录/注册/刷新都签发 JWT 访问令牌与刷新令牌，并附带用户视图；刷新与登录同时记录 UA/IP 的 SHA-256 摘要。

## 关键实现

- `register`（L41-L49）：`btxt.auth.registration-enabled` 为 false 时抛 `RegistrationClosedException`（L44-L46）；成功返回 201 与令牌对。
- `login`（L51-L54）：`accounts.authenticate` 后走 `tokens`。
- `refresh`（L56-L65）：`refreshTokens.rotate(raw, uaHash, ipHash)` 轮换，回查用户不存在按认证失败处理（L60-L61），重新签发访问令牌，响应新 refresh。
- `change-password`（L67-L73）：从 `JwtAuthenticationToken` 取 sub 解析 userId，成功后 204。
- `logout`（L75-L80）：`refreshTokens.revokeAll(userId)` 吊销该用户全部刷新令牌。
- `tokens`（L82-L88）：`jwt.issue` 签发访问令牌 + `refreshTokens.issue` 首次签发（新 family）。
- `uaHash`/`ipHash`（L90-L108）：User-Agent 与 `getRemoteAddr()` 做 SHA-256 十六进制，空值返回 null。
- 请求/响应记录（L110-L139）：username ≤64、密码/@NotBlank，`TokenResponse` 字段为 accessToken/refreshToken/tokenType/expiresInSeconds/user，`UserView.from` 不透出密码哈希。

## 依赖与契约

依赖 `AccountService`（register/authenticate/changePassword/findById）、`RefreshTokenService`（issue/rotate/revokeAll）、`JwtIssuer`（issue 返回 token 与 expiresIn）、`AccountExceptions`。鉴权契约：受保护端点要求 Bearer JWT，本控制器依赖 security 过滤器链注入 `Authentication`（L68-L70、L76-L78）。

## 风险与边界

- `ipHash` 取 `getRemoteAddr()`（L95），经反向代理时可能是代理地址，摘要不具备真实客户端区分度。
- 控制器直接强转 `JwtAuthenticationToken`（L70、L77），若链路换成其他认证类型会抛 ClassCastException。
- 刷新与登录不校验 UA/IP 摘要是否变化（仅记录），会话劫持检测不在本文件范围。
