# platform/foundation-app-gateway/src/main/java/com/btxt/foundation/gateway/GatewayErrors.java

- sha256: 685a818d9e70d902f2807e723a30339671b8b9e8847fd99833e45eb1c2a4ee7d
- category: code
- loc: 85
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

网关错误体工具：把 HTTP 状态码映射为稳定错误码、生成统一错误 JSON，并把上游非 2xx 响应「翻译」成网关自己的错误结构；同时负责字符串 JSON 转义与从上游错误体里提取 detail。

## 关键实现

- `codeForStatus`（L10-L27）：400/418→BAD_REQUEST、401、402 INSUFFICIENT_CREDITS、403、404、409 STATE_CONFLICT、410 USE_COMMERCE_UPLOAD、413 UPLOAD_TOO_LARGE、422 VALIDATION_FAILED、429 RATE_LIMITED、502、503、504 UPSTREAM_TIMEOUT；其余 ≥500 归 INTERNAL、否则 BAD_REQUEST。
- `body`（L29-L32）：固定四字段 `code/message/detail/request_id`，所有值经 `escape`。
- `wrap`（L34-L41）：上游体若已包含 `"code"` 字样则原样透传，否则按状态映射错误码+消息，并 `extractDetail`。
- `extractDetail`（L43-L66）：定位 `"detail"` 冒号后的字符串，处理反斜杠转义，遇未转义引号结束；无标记时截取原文前 300 字符。
- `messageFor`（L68-L76）：401/403/404/429 固定中文文案，其余按 5xx 区分「上游服务错误」或「请求失败」。
- `escape`（L78-L84）：转义反斜杠、双引号、换行与回车，null 记空串。

## 依赖与契约

被 `GatewayProxyController.writeError/writeResult`、`WsTicketController` 复用；不依赖 Spring。错误体契约：网关与核心服务对外一致的 `{code,message,detail,request_id}` 结构。

## 风险与边界

- `wrap` 以字符串包含 `"code"` 判断是否为规范错误体（L36），payload 正文含该字样会被误透传。
- `extractDetail` 为手写扫描（L43-L66），不支持完整 JSON 转义语义（如 `\uXXXX` 不还原）。
- `wrap` 对非法 JSON 也不会失败，属于尽力而为的透传策略。
