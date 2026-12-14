# platform/foundation-app-gateway/src/main/java/com/btxt/foundation/gateway/GatewayUpstream.java

- sha256: 91ae8bf4161305ee220d7251858d12b6ad5b5a91d178ba1c46800f54c6658333
- category: code
- loc: 32
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

网关到上游（core）的 HTTP 客户端封装：用 JDK `HttpClient` 把方法、头与字节体原样转发到 `baseUrl + pathAndQuery`，返回原始字节响应，供 WebSocket 多路复用代理转发请求。

## 关键实现

- 客户端字段（L15-L18）：`HttpClient.newBuilder()`，连接超时 5 秒，`followRedirects(NEVER)`（不跟随 3xx）。
- `send`（L20-L31）：`URI.create(baseUrl + pathAndQuery)` 字符串拼接（L23），单请求超时 60 秒（L24）。
- 请求头（L25）：`headers.forEach(builder::header)` 逐条透传，无白名单过滤。
- 请求体（L26-L28）：空数组用 `noBody()`，否则 `ofByteArray` 原样发送。
- 方法（L29-L30）：`builder.method(method, publisher)`，方法名由调用方给出，未做合法性校验；响应用 `BodyHandlers.ofByteArray()` 全量读入内存。

## 依赖与契约

仅依赖 JDK `java.net.http`。被 `MuxProxyHandler` 使用（同包处理器），是网关唯一出站通道。调用方负责提供上游基址、路径查询串、头集合与方法名；本类不注入 Spring 配置，超时与重定向策略为硬编码常量。异常 `IOException`/`InterruptedException` 直接抛给调用方处理。

## 风险与边界

- URL 由字符串拼接后交给 `URI.create`，`pathAndQuery` 若含 `../` 或完整 URL 片段可能改变目标主机/路径，缺少规范化与白名单校验。
- 头集合被无条件透传，`Host`、`Content-Length` 等受限头若由调用方传入会与 JDK 客户端自身设置冲突。
- 响应体全量缓冲到字节数组，无大小上限，大响应会直接占用堆内存。
- 无重试、无熔断、无连接池显式配置；`InterruptedException` 直接上抛且不恢复中断标志。
