# platform/foundation-catalog/pom.xml

- sha256: d8eb19fa0d1ec03430c019fe53d1ad5bb700dca46082b906119f69729eb8f462
- category: config
- loc: 30
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

商品/书目域模块 POM：依赖 foundation-common 与 MyBatis，承载上传、书籍、产品目录等能力的编译单元，是 order 与 flashsale 的上游依赖。

## 关键实现

- 内部依赖（L14-L18）：`foundation-common`，`${project.version}`。
- 持久层（L19-L23）：mybatis-spring-boot-starter 4.1.0，显式钉版本。
- 测试（L24-L28）：spring-boot-starter-test（test）。
- 全文 30 行，无 build 段、无第三方业务库依赖（无 micrometer、无 redis）。

## 依赖与契约

依赖方向 catalog → common；下游 foundation-order（pom L19-L23）与 foundation-flashsale（pom L19-L23）依赖本模块，因此 catalog 的公开类型是订单与秒杀的业务契约面。配套 schema 为 `V2__catalog.sql`（cat_uploads、cat_books、cat_products、cat_session_owners），`FileStorage` 读取 `btxt.uploads.dir` 的配置键由 app-core 的 application.yml 提供。

## 风险与边界

- 未引入 micrometer，catalog 内若要上报指标需由下游模块注入；当前无指标依赖。
- 书籍/上传表存在跨域外键语义（owner_user_id 指向账号域、upload_id 指向 cat_uploads），但没有数据库级外键约束，一致性由应用层保证。
- mybatis starter 版本在多模块重复声明，升级需逐处同步；未发现其他显式风险。
