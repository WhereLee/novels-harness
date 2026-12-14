# platform/foundation-app-core/src/main/java/com/btxt/foundation/core/internal/InternalSessionOwnerController.java

- sha256: 5887d183d927c63dc805ea4c9726132c00cf360401665762d2364b206eb2d9e0
- category: code
- loc: 53
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

会话归属的内部 HTTP 接口（`/internal/session-owners`）：提供登记、移除与查询三个端点，供网关在创建/删除 Python 会话时同步归属记录；字段为 snake_case，鉴权由 `/internal/**` 的 HMAC 过滤器保证。

## 关键实现

- `register`（L24-L28）：`POST /internal/session-owners`，校验归属后登记，固定返回 `Ack(true)`。
- `remove`（L30-L34）：`DELETE /internal/session-owners/{sessionId}?user_id=...`，调用 `owners.remove` 后返回 `Ack(true)`，不暴露是否实际删除。
- `owner`（L36-L43）：`GET /internal/session-owners/{sessionId}`，未登记返回 `OwnerView(false, null, null)`，否则返回 owned/ user_id/ book_id。
- 记录（L45-L52）：`RegisterRequest`（session_id/book_id/user_id）、`Ack(ok)`、`OwnerView(owned, user_id, book_id)`，与网关 `CoreInternalClient` 解析字段一一对应。

## 依赖与契约

依赖 `SessionOwnerService`（register/remove/ownerOf）与 `SessionOwner` 持久化对象。调用方：网关 `GatewayProxyController`（registerSession/removeSession）与 `MuxProxyHandler`/`WsTicketController`（sessionOwner）。契约：book 归属校验失败抛 `SessionOwnerConflictException`→409。

## 风险与边界

- `remove` 对不存在的记录也返回成功（L31-L34），网关删除会话后清理是无条件乐观语义。
- `register` 不做幂等约定：重复登记同一 session 会抛冲突异常，调用方须自行处理 409 场景（网关侧 createSession 失败会删除上游会话）。
- user_id 来自请求体而非会话上下文，完全信任内部签名调用方。
