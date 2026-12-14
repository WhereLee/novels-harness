# platform/foundation-catalog/src/main/java/com/btxt/foundation/catalog/service/FileStorage.java

- sha256: 3c9af309138a87d0fb2c960b063717f9dc92d2669cdc47c1860456b6b379a815
- category: code
- loc: 94
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

本地文件存储组件：把上传流写入按 userId 分目录的临时文件，边写边算 SHA-256 与大小，超 80MB 或空文件拒绝，成功后原子移动到 `<userId>/<uuid>.bin`；提供路径解析防穿越与静默删除。

## 关键实现

- 常量与根目录（L19-L25）：`MAX_BYTES = 80MB`；root 由 `btxt.uploads.dir`（默认 `/data/uploads`）绝对化并 normalize。
- `init`（L27-L30）：`@PostConstruct` 创建根目录。
- `store`（L32-L74）：创建用户目录与临时文件（L36-L38）；64KB 缓冲循环读，累计 size 超限立即抛 `UploadTooLargeException`（L44-L48），同时 `digest.update` 与写盘（L49-L50）；size 为 0 抛空文件异常（L53-L55）；storageKey 为 `userId/uuid.bin`，`ATOMIC_MOVE` 落位（L56-L59）。
- 异常路径（L61-L64）：目录/工具类异常包装为 `IllegalStateException("文件存储失败")`；`finally`（L65-L73）未移动成功则删除临时文件，删除失败仅吞掉。
- `deleteQuietly`（L76-L82）：去重清理场景静默失败。
- `resolve`（L84-L90）：normalize 后必须以 root 开头，否则抛 `InvalidUploadException("非法存储路径")`。
- `Stored` 记录（L92-L93）：storageKey/sha256/size。

## 依赖与契约

配置键 `btxt.uploads.dir`（L23）；异常 `CatalogExceptions.UploadTooLargeException/InvalidUploadException`；被 `CatalogService.upload` 调用并以 storageKey 回查去重。存储布局契约：`<root>/<userId>/<uuid>.bin`，DB 只存相对 key。

## 风险与边界

- 大小限制在读取过程中判定（L46），不信任 Content-Length，行为正确但超限前已写入最多 80MB 临时数据。
- `ATOMIC_MOVE` 要求临时文件与目标同文件系统（L38、L58 同目录，满足前提）。
- 本文件无读取/下载方法，消费方需自行按 `resolve` 取路径；跨实例共享依赖共享卷。
