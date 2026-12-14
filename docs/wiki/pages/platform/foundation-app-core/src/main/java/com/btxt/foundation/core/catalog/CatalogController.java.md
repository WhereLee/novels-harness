# platform/foundation-app-core/src/main/java/com/btxt/foundation/core/catalog/CatalogController.java

- sha256: dc21e9dd000d3663bbf5a0560cf5cb62fccdd8d3b5c61936ddc06f9c675e2ea4
- category: code
- loc: 88
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

目录 REST 接口：用户书的列表/上传/详情、在售商品列表与管理员创建商品包；上传为 multipart，归属校验在服务层完成，响应使用只读视图记录。

## 关键实现

- `books`（L40-L43）：`GET /api/catalog/books`，按当前用户列书。
- `upload`（L45-L51）：`POST /api/catalog/books`（consumes multipart/form-data），取 `file` 部件的原始文件名与输入流交 `CatalogService.upload`，201 返回 `BookView`。
- `book`（L53-L56）：`GET /api/catalog/books/{id}` 走 `getOwnedBook` 做归属校验。
- `products`（L58-L61）：`GET /api/catalog/products` 仅 ACTIVE 商品。
- `createProduct`（L63-L67）：`POST /api/admin/products`，校验后调 `ProductService.create`，201 返回 `ProductView`。
- `CreateProductRequest`（L69-L74）：sku @NotBlank ≤64、name @NotBlank ≤100、tokenAmount/priceCents 均 @Min(1)。
- 视图（L76-L87）：`BookView` 含 title/status/createdAt；`ProductView` 含 sku/name/tokenAmount/priceCents，不透出内部 id 关联字段。

## 依赖与契约

依赖 `CatalogService`（listBooks/upload/getOwnedBook）、`ProductService`（listActive/create）、`CurrentUser.id`、`MultipartFile`。权限契约：`/api/admin/products` 依赖 `SecurityConfig` 的 ROLE_ADMIN 匹配；上传大小上限由 `FileStorage`（80MB）与网关（85MB）两层约束。

## 风险与边界

- 上传直接消费 `file.getInputStream()`（L49），未限制 part 大小，超限依赖存储层流式检查抛 413。
- 管理员端点无控制器内角色校验，完全依赖路径级安全配置。
- 商品类型固定为 TOKEN_PACK（由 ProductService 写入），本接口无类型参数。
