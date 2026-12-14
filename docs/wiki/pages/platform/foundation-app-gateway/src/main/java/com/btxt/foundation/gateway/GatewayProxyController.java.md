# platform/foundation-app-gateway/src/main/java/com/btxt/foundation/gateway/GatewayProxyController.java

- sha256: bccb6d357e2d88d74e825eae76993f6577918f5b59860e88983a568f350a5b7d
- category: code
- loc: 430
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

网关统一入口控制器：把 `/commerce/**`、`/api/auth/**` 与其余 `/api/**` 按路径分流到 commerce-core 或 Python 上游，并在转发前后完成 JWT 子账号提取、书/会话归属校验、HMAC 签名与上下文头注入；同时负责 books 上传入口迁移（410）、WS 升级拒绝（501）与缺内部密钥时的 fail-closed（503）。

## 关键实现

- `pythonForwardBlocked`（L42-L43、L56-L57）：`context-secret` 为空且非 local profile 时，所有 Python 转发路径统一 503。
- 路由正则（L31-L34）：`BOOK_SESSIONS`、`SESSION_ROUTE`（/api/harness/sessions）、`SESSION_LEGACY`（/api/sessions）、`BOOK_ROUTE`（/api/books）；鉴权/路由判定用 `decodePath`（L76-L77、L346-L365），转发目标仍用原始 URI。
- `api`（L72-L143）：POST 上传入口返回 410 `USE_COMMERCE_UPLOAD`（L78-L83）；`Upgrade: websocket` 返回 501（L84-L88）；`subjectOf` 要求 JWT sub 可解析为 long（L97-L100、L367-L375）；books 会话 POST 走 `createSession`，其余先 `requireBookOwner`/`requireSessionOwner` 再转发。
- `createSession`（L145-L170）：捕获上游 2xx 响应并解析 `id`（L377-L385），`core.registerSession` 失败则 `cleanupSession` 删除上游孤儿会话并返回 503。
- `deleteSession`（L172-L188）：上游 200/404 时尽力 `core.removeSession`，失败仅告警。
- `readBody`（L260-L282）：先查 Content-Length 再流式累计，超过 `MAX_BODY_BYTES`（85MB，L30）返回 413。
- `upstreamHeaders`/`appendSignature`（L322-L344）：复制 Content-Type/Accept/Authorization/Idempotency-Key/X-Request-Id，并对「解码路径+原始 query」做 HMAC-SHA256 签名（TS/Nonce/Sig 头）。
- `writeResult`（L294-L307）：上游 >=400 时经 `GatewayErrors.wrap` 输出统一错误 JSON，否则原样回写 body。
- `contextHeaders`（L387-L401）：生成 `X-Btxt-Context`（sub+exp，最长 60 秒且不超过 JWT 到期）及 HMAC 签名。

## 依赖与契约

配置键：`btxt.gateway.python-base-url`（L47）、`btxt.gateway.commerce-base-url`（L48）、`btxt.gateway.context-secret`（L49）。依赖 `GatewayUpstream.send`、`CoreInternalClient`（bookOwner/sessionOwner/registerSession/removeSession）、`HmacSigner`、`GatewayErrors`、`GatewaySecurityConfig.requestId`。签名 canonical 与 Python 侧内部鉴权契约一致（L341-L344 注释）。

## 风险与边界

- 请求体整体读入内存（L268-L281），并发大时 85MB 上限仍可能造成内存压力。
- 签名用解码路径、转发用原始 URI（L341-L344），依赖 Python 按解码路径验签的契约假设。
- 归属服务异常被映射为 503（L211-L215、L228-L232），core 不可用时相关读接口整体不可用。
