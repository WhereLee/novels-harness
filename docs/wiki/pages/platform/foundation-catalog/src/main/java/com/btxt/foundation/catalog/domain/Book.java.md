# platform/foundation-catalog/src/main/java/com/btxt/foundation/catalog/domain/Book.java

- sha256: 1a8afca4805c92619ff5aa366919b85fdad72f8546f6eb80eaa7b21a94e8f553
- category: code
- loc: 15
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

书目的领域读模型：以 `record` 表达书 id、所有者、标题、来源、关联上传、解析状态、解析任务 id、指纹与创建时间。

## 关键实现

- 标识与归属（L6-L7）：`id`、`ownerUserId`（所有者用户 id）。
- 内容索引（L8-L9）：`title`、`source`（来源标记字符串，取值集合不在本文件）。
- 上传关联（L10）：`uploadId`，对应 `cat_uploads` 主键；`BookMapper.findByUploadId` 假设一对一。
- 状态（L11）：`BookStatus`，取值 `REGISTERED/PARSING/READY/FAILED`。
- 解析任务（L12-L13）：`parserJobId`（可空字符串）、`fingerprint`（内容指纹）。
- 时间（L14）：`createdAt`，列表查询按此列倒序。

## 依赖与契约

依赖 `java.time.LocalDateTime` 与同包 `BookStatus`。字段与 `BookMapper.COLUMNS` 对应；其中 `fingerprint` 被读取但 `insert` 不写入，说明该列由其他写入路径或数据库默认值填充。被 `InternalCatalogController` 用于向网关返回 `ownerUserId`，属于跨服务契约的一部分。

## 风险与边界

- `parserJobId`、`fingerprint` 可为 null，但记录未标注可空语义，调用方需自行判空。
- 无 `status` 迁移方法，`REGISTERED→PARSING→READY/FAILED` 的合法性只由服务层保证。
- `source` 为自由字符串，无枚举约束，统计与过滤口径依赖约定。
- 未发现显式安全风险。
