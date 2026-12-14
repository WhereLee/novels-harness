# platform/docker-compose.prod.yml

- sha256: 6988ff8d90c1a4708f49f1069f0bf2fcc81c8906e02cc51c05e16b2edec29485
- category: config
- loc: 22
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

生产 overlay：叠加在 `docker-compose.yml` 之上使用（L1-L2 明确禁止单独使用），只做两件事——为两个应用激活 `prod` profile，并用 Compose `${VAR:?msg}` 语法强制注入三个必需密钥变量。

## 关键实现

- commerce-core（L11-L15）：`SPRING_PROFILES_ACTIVE: prod`、`BTXT_JWT_SECRET: ${BTXT_JWT_SECRET:?BTXT_JWT_SECRET is required}`、`BOOKFRIEND_INTERNAL_AUTH_SECRET: ${BOOKFRIEND_INTERNAL_AUTH_SECRET:?...}`。
- quota-gateway（L17-L22）：同上两项，外加 `BTXT_GATEWAY_CORS_ALLOWED_ORIGINS` 必填（L22）。
- 不重复声明 `mem_limit`/`TZ`/`ports`（L7 注释），全部继承 base。

## 依赖与契约

依赖 base 文件中的服务名；三个变量分别对应两份 application-prod.yml 置空后的必填项：JWT 密钥被 `SecurityConfig`（prod 下 `DevSecrets.isPlaceholder` 抛 `IllegalStateException`）与 `GatewaySecurityConfig` 读取，内部密钥被 `InternalHmacFilter` 与网关 `CoreInternalClient`/`MuxProxyHandler` 读取，CORS 白名单被 `GatewaySecurityConfig` 校验（空、通配符、本机地址均拒绝）。`${VAR:?}` 使 `docker compose config` 在变量缺失时直接非零退出，避免静默回落 dev 默认值。

## 风险与边界

- 仅覆盖环境变量，不改变镜像、端口、资源限额；生产资源配额仍需另行 overlay。
- 未注入 `REDIS_HOST`/`REDIS_PORT`，依赖 base 的 `redis` 服务名默认值。
- `${VAR:?msg}` 在 `docker compose up` 时同样触发失败，CI 需要先导出三个变量；未发现其他显式风险。
