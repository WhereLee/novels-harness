# platform/foundation-app-gateway/src/main/resources/application-prod.yml

- sha256: a1df319e40ae1f51d4a21afc0db8f73ff0d08effa6acaa0121f35f2efaed0489
- category: config
- loc: 12
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

网关的 prod profile 覆盖：把 JWT 密钥、内部 HMAC 上下文密钥、CORS 白名单三项的默认值清空，使缺失环境变量时在启动阶段失败。

## 关键实现

- L1-L5 注释：`SPRING_PROFILES_ACTIVE=prod` 激活；三个变量的守卫归属分别为 `GatewaySecurityConfig`（入站 JWT 校验）、`CoreInternalClient`/`MuxProxyHandler`（出站 HMAC）、`GatewaySecurityConfig`（CORS 白名单，不得为空/本机地址）。
- `btxt.security.jwt-secret: ${BTXT_JWT_SECRET:}`（L8）：覆盖 application.yml L46 的 dev 兜底。
- `btxt.gateway.context-secret: ${BOOKFRIEND_INTERNAL_AUTH_SECRET:}`（L10）。
- `btxt.gateway.cors.allowed-origins: ${BTXT_GATEWAY_CORS_ALLOWED_ORIGINS:}`（L12）：默认空串，覆盖 application.yml L56 的 localhost 白名单。

## 依赖与契约

`GatewaySecurityConfig` 构造器在 prod 下执行四类校验：JWT 密钥不得为占位值（`InternalSecrets.isDevPlaceholder`），CORS 列表不得为空、不得含 `*`、每个 origin 必须有 scheme 与 host 且不得是本机/未指定绑定地址（别名集合 + `InetAddress.isLoopbackAddress()/isAnyLocalAddress()` 判定）。CORS 的 `*` 与空判定只在 prod 分支执行。三项变量由 docker-compose.prod.yml L20-L22 以 `${VAR:?}` 强制注入。

## 风险与边界

- CORS 的 host 判定对数字 host 走 `InetAddress.getByName`，域名不做 DNS 解析即视为非本机（代码注释明确），因此把域名解析到 127.0.0.1 的白名单项仍会被放行。
- 本文件只清空三项，`python-base-url`/`commerce-base-url` 在 prod 继续沿用 compose 注入或 application.yml 默认，未强制。
- 若部署误用非 prod 的 profile 名（如 `production`），全部守卫不生效；未发现其他显式风险。
