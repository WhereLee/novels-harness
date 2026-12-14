# platform/foundation-app-core/src/main/java/com/btxt/foundation/core/config/SecurityConfig.java

- sha256: eb4142a46495a2f647ba80a9a7675d6ec5707d914441281566c232e1a28924e5
- category: code
- loc: 104
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

核心服务安全与基础 Bean 配置：提供 UTC Clock、BCrypt(12) 密码编码器、HS256 JwtEncoder/JwtDecoder，配置无状态过滤器链与角色映射，并在 prod profile 下拒绝占位 JWT 密钥；额外挂载强制改密过滤器。

## 关键实现

- 构造器守卫（L39-L47）：prod 且 `DevSecrets.isPlaceholder(secret)` 时抛启动异常，消息固定提示设置 BTXT_JWT_SECRET（L33-L35）。
- 基础 Bean（L49-L67）：`Clock.systemUTC()`；`BCryptPasswordEncoder(12)`；JwtEncoder 用 `ImmutableSecret`，JwtDecoder 固定 HS256。
- `securityFilterChain`（L69-L85）：CSRF 关闭、STATELESS；`/api/auth/register|login|refresh`、`/actuator/health/**`、`/v3/api-docs/**`、`/swagger-ui/**`、`/internal/**` permitAll；`/api/admin/**` 要求 ROLE_ADMIN；其余 authenticated；JWT 解码接入并映射 roles。
- 过滤器顺序（L83）：`MustChangePasswordFilter` 插在 `BearerTokenAuthenticationFilter` 之后，对已认证请求做改密拦截。
- `key`（L87-L89）：secret 字节构造 `HmacSHA256` 密钥。
- `jwtAuthenticationConverter`（L91-L103）：`roles` 声明加 `ROLE_` 前缀生成权限。

## 依赖与契约

配置键 `btxt.security.jwt-secret`（L40）；依赖 `DevSecrets`、`MustChangePasswordFilter`（同包）。契约：`/internal/**` 的 permitAll 以 `InternalHmacFilter`（@Order(-200)）作为实际门禁；JWT 由同密钥的 `JwtIssuer` 签发。

## 风险与边界

- Swagger 与 api-docs 在所有 profile 均放行（L76-L77），生产暴露面取决于部署层是否屏蔽。
- `/internal/**` permitAll（L78）意味着安全完全依赖 HMAC 过滤器装配；若过滤器缺失将裸奔。
- 密钥仅做占位值守卫，未校验长度/熵。
