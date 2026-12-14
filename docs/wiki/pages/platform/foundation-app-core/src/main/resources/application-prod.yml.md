# platform/foundation-app-core/src/main/resources/application-prod.yml

- sha256: c509aaf2a2096870b0c302dbef7672d54dc9f65dbd7fd78570547ee9fbb91555
- category: config
- loc: 9
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

核心应用的 prod profile 覆盖：把两个安全密钥的 dev 兜底值显式清空，使环境变量缺失时由启动守卫 fail-fast，而不是静默使用开发占位密钥。

## 关键实现

- L1-L4 注释：声明 `SPRING_PROFILES_ACTIVE=prod` 激活，并点名两个消费者——`SecurityConfig`（JWT HS256 签名/验签）与 `InternalHmacFilter`（`/internal/**` 入站 HMAC 校验）。
- `btxt.security.jwt-secret: ${BTXT_JWT_SECRET:}`（L7）：默认空串，覆盖 application.yml L51 的 dev 兜底值。
- `btxt.internal.secret: ${BOOKFRIEND_INTERNAL_AUTH_SECRET:}`（L9）：默认空串，覆盖 application.yml L54。

## 依赖与契约

与代码守卫严格配对：`SecurityConfig` 构造器在 `prod` profile 且 `DevSecrets.isPlaceholder(secret)` 时抛 `IllegalStateException`（空串、`dev-secret`、`change-me`、`dev-only*` 均命中）；`InternalHmacFilter` 同样在 prod 下用 `DevSecrets.isPlaceholder` 拒绝空白与公开占位值。两个变量由 docker-compose.prod.yml L14-L15 以 `${VAR:?}` 强制传入，形成「Compose 变量缺失就失败」+「Spring 守卫二次兜底」的双层保护。

## 风险与边界

- 仅清空字符串并未校验长度/熵：任意非占位值的短密钥（如 `x`）可通过守卫，密钥强度无下限。
- 本文件不覆盖 `btxt.gateway.*`（属网关），也不覆盖 Redis/数据源；prod 下这些仍沿用 application.yml 与环境变量。
- 两处守卫抛异常只发生在 prod，其他 profile（如误用 `staging`）仍允许空密钥启动；未发现其他显式风险。
