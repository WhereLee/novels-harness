# platform/foundation-app-gateway/src/main/resources/application.yml

- sha256: 95383f3fe8f8cc277539f6cdf4405c4328fd4cd281746bab67073adfd579a4c4
- category: config
- loc: 56
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

网关应用（quota-gateway）默认配置：应用名 quota-gateway、8080 端口、Redis、Actuator 探针（readiness 仅 Redis，无 DB）、以及 `btxt.gateway.*` 上游基址、上下文密钥、多路复用寿命与 CORS 白名单。

## 关键实现

- 应用与时区（L1-L6）：`spring.application.name=quota-gateway`，Jackson 时区 Asia/Shanghai。
- 停机（L7-L8、L23）：30s 优雅停机。
- Redis（L9-L16）：`${REDIS_HOST:redis}`/`${REDIS_PORT:6379}`，连接/读超时 2s。
- multipart（L17-L19）：`enabled: false`，网关不解析文件上传，上传由核心应用处理。
- 服务（L21-L23）：端口 8080。
- 管理端点（L25-L42）：暴露 `health,info,prometheus`；liveness=`livenessState`，readiness=`readinessState,redis`（L42）；L37 注释说明网关无 DB。
- 安全（L44-L46）：`btxt.security.jwt-secret` 带 dev 兜底。
- 网关上游（L47-L52）：`python-base-url=${PYTHON_AI_BASE_URL:http://python-ai:8000}`；`python-ws-base-url` 嵌套回退到同一变量（L49）；`commerce-base-url=${COMMERCE_CORE_BASE_URL:http://commerce-core:8081}`（L50）；`context-secret=${BOOKFRIEND_INTERNAL_AUTH_SECRET:}`（L51，默认空）；`mux-max-lifetime-minutes=30`（L52）。
- CORS（L53-L56）：`allowed-origins` 默认 `http://localhost:5173,http://127.0.0.1:5173`，注释（L54-L55）指出 prod 下不得为空、不得含 localhost/127.0.0.1，由 `GatewaySecurityConfig` 启动守卫校验。

## 依赖与契约

读取方：`GatewaySecurityConfig`（jwt-secret、cors.allowed-origins）、`GatewayProxyController`（python-base-url、commerce-base-url、context-secret）、`CoreInternalClient`（commerce-base-url、context-secret）、`MuxProxyHandler`（python-base-url、python-ws-base-url、context-secret、mux-max-lifetime-minutes）。`WsTicketService` 读取的 `btxt.gateway.ws-ticket-ttl-seconds` 默认 60 秒未在本文件出现，属代码内默认值。

## 风险与边界

- `context-secret` 为空时出站 HMAC 语义由客户端代码决定（prod 守卫阻止空值上线），dev 下不配置即无签名。
- CORS 默认值只服务 Vite 开发服务器（5173），任何其他前端端口需显式覆盖。
- `ws-ticket-ttl-seconds` 未在配置中显式化，容易在文档层面被漏记；未发现其他显式风险。
