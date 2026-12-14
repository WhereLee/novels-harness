# platform/foundation-app-core/src/test/java/com/btxt/foundation/core/MyBatisMySqlIT.java

- sha256: e14c5de612be968a1624b27bac54e6b2d0ff6907a9eaec0b6ae46b17c426f178
- category: test
- loc: 50
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

最小化的持久层冒烟：在真实 MySQL 8.4 容器上启动 Spring 上下文（关闭 Flyway），只断言 MyBatis 的 `SqlSessionFactory` 能被装配出来，用于隔离"数据源/驱动/MyBatis 版本不兼容"这一类启动期故障。

## 关键实现

- `@SpringBootTest(properties = "spring.flyway.enabled=false")`（L18）：显式关闭迁移，使本用例不依赖建表脚本，上下文只需数据源即可启动。
- `@Testcontainers` + `MySQLContainer("mysql:8.4.13")`（L19、L32-L33）：容器为静态字段，随类生命周期启停。
- `@DynamicPropertySource datasource(...)`（L35-L41）：注入 `spring.datasource.url/username/password`（直接取容器值）与 `btxt.uploads.dir`（指向 `Files.createTempDirectory` 的临时目录，L22-L30 静态块）。
- `mybatisBootsAgainstMysql84`（L46-L49）：以 `@Autowired(required = false)` 的 `SqlSessionFactory`（L43-L44）为准，`assertNotNull` 即通过。`required=false` 保证缺失时是断言失败而非注入期异常，失败信息更清晰。

## 依赖与契约

依赖 Docker 可用、`mysql:8.4.13` 镜像可拉取；依赖 Spring Boot 的 MyBatis 自动配置与 MySQL 驱动在类路径上。被验证的隐含契约：数据源键名 `spring.datasource.*` 与 `btxt.uploads.dir` 是上下文启动的必备外部输入（本类不覆盖 Flyway 建表，故与 schema 无关）。

## 风险与边界

- 断言只有"bean 非空"，不验证 mapper 方法可执行、SQL 方言或事务行为，无法代表持久层真实可用。
- 关闭 Flyway 后上下文与真实 schema 解耦，表结构错误类问题不会在本类暴露。
- 每类各起一个 MySQL 容器（与其他 IT 同镜像但不共享），镜像冷启动是本类主要耗时来源。
- 未断言数据源连接串实际指向容器（如池未懒加载），理论上可能存在假通过。
