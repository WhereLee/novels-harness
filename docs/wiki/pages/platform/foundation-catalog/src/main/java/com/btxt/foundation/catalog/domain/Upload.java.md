# platform/foundation-catalog/src/main/java/com/btxt/foundation/catalog/domain/Upload.java

- sha256: c19814d69a63dd4089d2fbf61c95e9e8bfd195ceafda54313e9d6b20a38f3f15
- category: code
- loc: 14
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

上传记录的领域读模型：以 `record` 表达上传 id、所有者、原始文件名、内容 SHA-256、字节数、存储键、处理状态与创建时间。

## 关键实现

- 标识与归属（L6-L7）：`id`、`ownerUserId`。
- 文件元信息（L8-L9）：`originalName`（用户原始文件名）、`sha256`（内容摘要，用于去重）。
- 容量与位置（L10-L11）：`sizeBytes`（字节）、`storageKey`（对象存储键，格式由写入方决定）。
- 状态（L12）：`UploadStatus`，取值 `STORED/IMPORTING/IMPORTED/FAILED`。
- 时间（L13）：`createdAt`。

## 依赖与契约

依赖 `java.time.LocalDateTime` 与同包 `UploadStatus`。字段与 `UploadMapper.COLUMNS` 的别名一一对应（`size_bytes AS sizeBytes`、`storage_key AS storageKey`）。被 `CatalogService` 在上传播入解析流程时读取；`sha256` 与 `ownerUserId` 组成去重键（`findByOwnerAndSha`）。

## 风险与边界

- `sha256` 为字符串，未声明长度/十六进制格式，合法性依赖写入侧。
- `storageKey` 直接暴露存储内部路径语义，若原样返回给前端会泄露桶结构（是否返回由控制器决定）。
- 无状态迁移方法，`STORED→IMPORTING→IMPORTED/FAILED` 的合法性不在本类型内保证。
- 未发现显式安全风险。
