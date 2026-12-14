# platform/foundation-catalog/src/main/java/com/btxt/foundation/catalog/persistence/BookMapper.java

- sha256: f4b925302f01bc1efbaebc9f00a493671080f2626f99d1d26fb89395ed7efe75
- category: code
- loc: 45
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

`cat_books` 表的 MyBatis 注解映射接口：登记书籍（含来源、上传关联、解析状态），并按 id、上传 id、所有者三种维度查询。SQL 全部以注解内联，无 XML。

## 关键实现

- `COLUMNS`（L14-L17）：文本块集中列清单与别名，`owner_user_id AS ownerUserId`、`upload_id AS uploadId`、`parser_job_id AS parserJobId` 等下划线转驼峰。
- `insert`（L19-L31）：写入 `owner_user_id,title,source,upload_id,status,created_at` 六列；`status` 以 String 传入（调用方给枚举名），`created_at` 由外部 `now` 提供。
- `lastInsertId`（L33-L34）：`SELECT LAST_INSERT_ID()`，紧接 insert 取回自增主键。
- `findById`（L36-L37）：按主键取单行，无状态过滤。
- `findByUploadId`（L39-L40）：`WHERE upload_id = ? LIMIT 1`，隐含"上传与书籍一对一"假设。
- `listByOwner`（L42-L44）：按 `created_at DESC, id DESC` 双键排序，保证同秒创建时的稳定顺序。

## 依赖与契约

依赖 `com.btxt.foundation.catalog.domain.Book` 记录（含 `ownerUserId/uploadId/parserJobId/fingerprint` 等字段）。表 `cat_books` 需提供 `id` 自增、`upload_id`、`owner_user_id` 索引。`@Mapper` 由 `MyBatisConfig` 的 `MapperScan(basePackages="com.btxt.foundation", annotationClass=Mapper)` 扫描注册。

## 风险与边界

- `fingerprint` 列被 `COLUMNS` 读取但 `insert` 不写入，该字段在前述插入路径上只能为数据库默认值或 NULL。
- `lastInsertId` 依赖同一连接/事务语义，跨连接调用会拿到别的会话的最后插入 id，本文件无事务边界声明。
- `findByUploadId` 用 `LIMIT 1` 容忍重复，重复不存在时无报错，重复数据会被静默忽略。
- 无更新语句，状态流转（如解析完成）必须由其他 Mapper 承担，本文件不可见。
