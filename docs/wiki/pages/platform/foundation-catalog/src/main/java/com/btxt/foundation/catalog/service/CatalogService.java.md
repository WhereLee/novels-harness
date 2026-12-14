# platform/foundation-catalog/src/main/java/com/btxt/foundation/catalog/service/CatalogService.java

- sha256: 7a533d75c4b5f4f21b7c367be3bffdb62635bc903c04d0c6c2a11bf0e31874e1
- category: code
- loc: 113
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

书目录服务：处理文件上传入库（存储、按用户+sha256 去重、登记 upload 行、创建 Book 记录），提供用户书列表与归属校验读取；文件名做路径剥离与长度截断，标题从原始文件名推导。

## 关键实现

- `upload`（L32-L70）：先 `storage.store` 落盘得到 storageKey/sha256/size（L34）；按 `findByOwnerAndSha` 去重，命中则删除新文件并复用既有 upload 与其 Book（L35-L42）。
- 插入 upload（L48-L52）：`UploadStatus.STORED`；`DuplicateKeyException` 竞态时删除临时文件并回查赢家（L53-L63），赢家已有 Book 直接返回，否则沿用其 uploadId。
- 新建 Book（L67-L69）：状态 `REGISTERED`，source 固定 "upload"，标题取 `titleOf(originalName)`，回读返回。
- `listBooks`（L72-L74）：按 owner 列表。
- `getOwnedBook`（L76-L82）：不存在或 owner 不匹配抛 `BookNotFoundException`；`bookOwnerOf`（L84-L90）仅存在性校验（供内部接口）。
- `safeName`（L92-L99）：空名回退 "upload"，剥离 `/` 与 `\` 前缀路径，截断 255。
- `titleOf`（L101-L112）：去扩展名、trim、空则 "未命名"、截断 200。

## 依赖与契约

依赖 `UploadMapper`（按 owner+sha 查询/插入）、`BookMapper`（按 uploadId 查询/插入/列表）、`FileStorage`（store/deleteQuietly）、`Clock`。异常 `CatalogExceptions` 由全局 handler 映射。去重契约：同一用户同一内容只保留一条 upload 与一本 Book。

## 风险与边界

- 先写文件后查重（L34-L37），重复上传会短暂占用磁盘再被 `deleteQuietly` 清理。
- 去重命中但 `books.findByUploadId` 为空时，会为该 upload 重新建 Book（L38-L46），可能出现一 upload 对多 Book 的记录。
- 存储失败与数据库失败不在同一事务语义内，文件已落盘但 DB 插入失败时会留下孤儿文件（本文件未见补偿逻辑）。
