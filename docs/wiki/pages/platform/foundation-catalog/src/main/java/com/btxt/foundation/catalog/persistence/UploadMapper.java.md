# platform/foundation-catalog/src/main/java/com/btxt/foundation/catalog/persistence/UploadMapper.java

- sha256: 2bd467a35ff09f1b6cac3eea175009e518995e445c993e5c4f75ee96649ece86
- category: code
- loc: 42
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

`cat_uploads` 上传记录的注解映射：登记上传（原始文件名、内容哈希、字节数、存储键、状态），按 id 查询，以及按"所有者 + 内容哈希"查询用于去重判定。

## 关键实现

- `COLUMNS`（L13-L16）：`original_name AS originalName`、`size_bytes AS sizeBytes`、`storage_key AS storageKey` 等下划线转驼峰。
- `insert`（L18-L31）：写 7 列，`status` 以 String 参数传入，`created_at` 用外部 `now`（L22）。
- `lastInsertId`（L33-L34）：`SELECT LAST_INSERT_ID()`，紧随 insert 取主键。
- `findById`（L36-L37）：主键查询，无所有者约束，鉴权需调用方补齐。
- `findByOwnerAndSha`（L39-L41）：`WHERE owner_user_id = ? AND sha256 = ? LIMIT 1`，双 `@Param`。

## 依赖与契约

映射到 `com.btxt.foundation.catalog.domain.Upload`（`status` 为 `UploadStatus`，依赖列值与枚举名一致）。表 `cat_uploads` 需 `id` 自增、`(owner_user_id, sha256)` 上有索引以支撑去重查询；`@Mapper` 由 `MyBatisConfig` 统一扫描注册。存储键 `storage_key` 的具体格式由调用方决定，本文件不校验。

## 风险与边界

- 去重查询限定在单用户内，跨用户相同哈希不会命中，去重语义只在同一所有者范围内成立。
- `LIMIT 1` 使重复上传被静默折叠，调用方无法得知存在多条同哈希记录。
- 无状态更新语句，`IMPORTING/IMPORTED/FAILED` 等流转必须由其他 Mapper 承担，本文件不可见。
- `findById` 不带 `owner_user_id` 条件，越权读取防护完全依赖上层判断。
