# platform/pom.xml

- sha256: d47c5250ece06f049f521f7323438a76f4eb2e8152984e394541fb600560963d
- category: config
- loc: 37
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

平台 Maven 聚合根：`btxt-platform` 父 POM（packaging=pom），统一 Spring Boot 父级、Java 版本、11 个子模块清单与 `com.btxt:0.1.0-SNAPSHOT` 坐标。

## 关键实现

- 父级（L7-L12）：`spring-boot-starter-parent` 4.2.0，`relativePath` 为空，表示从仓库解析而非相对目录。
- 坐标与打包（L14-L18）：groupId `com.btxt`、artifactId `btxt-platform`、version `0.1.0-SNAPSHOT`、packaging `pom`。
- 模块清单（L20-L32）：foundation-common、-account、-catalog、-wallet、-order、-payment、-flashsale、-quota、-app-core、-app-gateway、-contract，共 11 个。
- 属性（L34-L36）：仅声明 `java.version=21`，无 `dependencyManagement`、无自定义 `properties` 版本锁。

## 依赖与契约

所有子模块以本 POM 为 parent 继承 Spring Boot BOM 与 Java 21；跨模块依赖在子 POM 用 `${project.version}` 引用本 POM 的 `0.1.0-SNAPSHOT`（如 foundation-order/pom.xml L16-L17）。声明顺序把 `foundation-contract` 放在最后，但其 POM 依赖全部业务模块，Maven reactor 会按依赖关系重排构建顺序，声明次序不构成约束。

## 风险与边界

- 版本集中点：升级 Boot 只改 L10，但 Boot BOM 未管理的库（springdoc、testcontainers、archunit、mybatis starter）分散在子模块各自钉版本，存在版本漂移。
- 仅设 `java.version=21`，未声明 maven-compiler-plugin，编译参数行为依赖父 POM 默认，未在本文件固化。
- 无 enforcer、无 flatten、无发布仓库配置；未发现其他显式风险。
