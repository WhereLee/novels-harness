# platform/foundation-app-core/src/main/java/com/btxt/foundation/core/internal/InternalCatalogController.java

- sha256: 6c8506bf28c1e70112cb9151bbd5e0fee148629513cd359220439762f085f64c
- category: code
- loc: 33
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

内部归属查询端点：按书 id 返回该书是否存在及其所有者用户 id，供网关侧在会话建立前核对书归属；书不存在时以 `exists=false` 正常响应，而不是 404。

## 关键实现

- 路由（L11-L13）：`@RestController` + `@RequestMapping("/internal/books")`，构造注入 `CatalogService`。
- `owner(long bookId)`（L21-L29）：`@GetMapping("/{bookId}")`，调用 `catalog.bookOwnerOf(bookId)`（L24）。
- 命中（L25）：返回 `BookView(true, book.id(), book.ownerUserId())`。
- 未命中（L26-L28）：仅捕获 `CatalogExceptions.BookNotFoundException`，返回 `BookView(false, bookId, null)`，`owner_user_id` 用 `Long` 装 null。
- 视图（L31-L32）：`record BookView(boolean exists, long book_id, Long owner_user_id)`，组件名即 JSON 字段名。

## 依赖与契约

依赖 `CatalogService.bookOwnerOf(long)`（`CatalogService` L84）与 `Book` 记录，异常来自 `CatalogExceptions.BookNotFoundException`。路由前缀 `/internal/` 位于内部面，按网关上下文约定应由内网 HMAC 密钥保护（保护机制不在本文件）。响应字段为 snake_case（`book_id/owner_user_id`），与本模块其他接口的 camelCase 风格不一致。

## 风险与边界

- 记录组件命名采用下划线，导致 JSON 字段为 `book_id`/`owner_user_id`；若处理器开启驼峰命名策略，实际输出会与本文件声明不一致。
- 不存在场景返回 200 而非 404，"存在性探测"可被无条件调用，未授权调用可枚举书籍归属。
- 仅捕获 `BookNotFoundException`，其余运行时异常（数据库错误等）仍冒泡到统一处理器。
- 本文件未见任何鉴权注解或密钥校验，保护完全依赖路由分组与网关。
