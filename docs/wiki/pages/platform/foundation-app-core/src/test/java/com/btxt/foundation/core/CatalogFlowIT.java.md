# platform/foundation-app-core/src/test/java/com/btxt/foundation/core/CatalogFlowIT.java

- sha256: f7dd6bd7aa5dc275a62e8fa474c61ed171f97551e34d5a3fce57339c5381b9ac
- category: test
- loc: 134
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

书库与商品目录流程：上传去重、按用户隔离、越权 404、空文件 400、商品列表，以及普通用户访问管理接口被拒（403）。

## 关键实现

- 上传去重（L68-L73）：alice 用同一内容上传两次，两次返回的 `$.id` 相等，说明服务端按内容/校验和去重而非每次新建。
- 列表隔离（L75-L82）：alice 列表长度 1 且首元素 id 为该书；bob 列表长度为 0，证明目录按用户隔离。
- 越权负控制：bob 取 alice 的书得 404（L84-L85）；alice 自己取得 200 且 `$.title` 为 `douluo`（源于上传文件名 `douluo.txt`，L87-L89、L122）。
- 输入校验：0 字节 `empty.txt` 上传得 400（L91-L94）。
- 商品：`products.create("pack-1", ...)` 后 `/api/catalog/products` 长度 1、`$[0].sku` 为 `pack-1`（L96-L100）。
- 权限负控制：普通用户 POST `/api/admin/products` 得 403（L102-L108）。

## 依赖与契约

`@SpringBootTest` + `@AutoConfigureMockMvc` + `@Testcontainers`（L31-L33），`MySQLContainer("mysql:8.4.13")`（L47）；`@DynamicPropertySource`（L49-L55）注入 datasource 三键与 `btxt.uploads.dir`（临时目录，L38-L44）。接口约定：上传为 multipart 字段 `file`，成功 201 且响应含 `id`；书标题取自文件名去掉扩展名；`/api/catalog/products` 直接返回数组。

## 风险与边界

- `$.title` 等于 `douluo` 属实现假设（文件名派生标题），改标题策略即碎。
- 去重结论仅由"两次 id 相等"推出，未校验存储条目数与磁盘文件数。
- 未覆盖超大文件、非文本 MIME、非法编码等上传边界，也未覆盖分页/搜索参数。
- 商品创建直接调用服务层绕过鉴权，等于假定管理端创建权限不在 catalog 服务内。
