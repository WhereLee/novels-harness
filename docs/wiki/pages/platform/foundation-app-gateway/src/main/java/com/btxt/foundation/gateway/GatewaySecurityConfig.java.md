# platform/foundation-app-gateway/src/main/java/com/btxt/foundation/gateway/GatewaySecurityConfig.java

- sha256: bb62d9b8e3586c4349c37ef551b2d9ce656075da2e896444cba86c49029790d1
- category: code
- loc: 213
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

网关安全配置：构建 HS256 JWT 解码器与无状态 SecurityFilterChain，处理 CORS 白名单，并在 prod profile 下对 JWT 密钥与 CORS 配置做启动期守卫，禁止占位密钥、空白名单、通配符与本机地址。

## 关键实现

- 默认白名单（L38）：仅 `http://localhost:5173`、`http://127.0.0.1:5173`；本机别名集合（L41-L42）含 localhost、127.0.0.1、0.0.0.0 与 IPv6 回环写法。
- 构造器守卫（L54-L86）：prod 下 `InternalSecrets.isDevPlaceholder` 命中即抛异常（L58-L62）；CORS 白名单不得为空（L66-L69）、不得含 `*`（L70-L74）、origin 必须可解析出 scheme+host（L75-L79）、不得为本机地址（L80-L84）。
- `isLocalOrigin`（L96-L113）：别名精确命中；数字 host（含冒号或 IPv4 字面量）才交给 `InetAddress` 判断 loopback/anyLocal，普通域名不做 DNS 解析。
- `originHost`（L116-L135）：host 小写、去 IPv6 方括号、去末尾点（L127-L130）以防 `localhost.` 绕过。
- `jwtDecoder`（L151-L155）：`btxt.security.jwt-secret` 构造 HS256 `NimbusJwtDecoder`。
- `gatewayChain`（L157-L178）：禁用 CSRF、启用 CORS、STATELESS；`/api/auth/register|login|refresh`、`/actuator/health/**`、`/api/remote.mux` permitAll，其余 authenticated；未认证入口点直接写 JSON 401。
- `corsConfiguration`（L180-L187）：显式 origins、允许任意头/方法、`allowCredentials=true`。
- `converter`（L195-L207）：JWT `roles` 声明映射为 `ROLE_` 前缀权限。

## 依赖与契约

配置键：`btxt.security.jwt-secret`（L55）、`btxt.gateway.cors.allowed-origins`（L56，默认 L38）。依赖 `InternalSecrets` 占位值判定与 nimbus-jose 的 `ImmutableSecret`（L3 导入，未直接使用）。`requestId`（L209-L212）供入口点与控制器复用。

## 风险与边界

- `/api/remote.mux` 在过滤器链中 permitAll（L166），其 ticket 鉴权完全依赖握手拦截器，安全边界不在本文件。
- prod 守卫依赖 profile 判定（L58），非 prod 环境仍允许默认开发密钥。
- `allowCredentials=true` 下 origins 必须精确（L182-L185），运维忘记配置时 prod 启动即失败，属预期 fail-fast。
