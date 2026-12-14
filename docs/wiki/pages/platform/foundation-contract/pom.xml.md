# platform/foundation-contract/pom.xml

- sha256: 48604d025a4222486c638651b278ed2b969dcdd125bbaa904ea6969d8af8048d
- category: config
- loc: 66
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

契约/架构测试模块：聚合全部 8 个 foundation 业务模块的编译产物，并引入 ArchUnit 1.4.1（test scope），用于对该模块可见的全部类做架构约束校验；本身不产出可执行应用。

## 关键实现

- 全量业务依赖（L14-L53）：common（L14-L18）、account（L19-L23）、catalog（L24-L28）、wallet（L29-L33）、order（L34-L38）、payment（L39-L43）、flashsale（L44-L48）、quota（L49-L53），全部 `${project.version}` 且默认 compile scope。
- 架构测试（L54-L59）：`com.tngtech.archunit:archunit-junit5:1.4.1`，scope test。
- 测试基座（L60-L64）：spring-boot-starter-test，scope test。
- 无 build 段：不配置 spring-boot-maven-plugin，也不绑定 failsafe，因此本模块只跑 surefire 单测。

## 依赖与契约

依赖方向为「contract → 所有业务模块 → common」，是全仓唯一允许看到全部业务包的模块，符合架构测试需要全图可见的定位。由于编译期依赖全部模块，任一业务模块编译失败都会阻断本模块构建；反过来本模块不会被 app-core 或 app-gateway 依赖，不进入任何运行时镜像。

## 风险与边界

- 所有业务依赖为 compile scope 而非 test scope，依赖图会被下游误读为「契约模块是运行时依赖」；当前 app-core/app-gateway 的 POM 未引用它，故无实际运行时耦合。
- 未显式声明 `junit-jupiter` 引擎版本，依赖 archunit-junit5 传递与 Boot BOM 的协调，存在测试引擎版本漂移。
- 本 POM 不含任何源文件路径信息，ArchUnit 规则的具体内容不在本文件，未发现其他显式风险。
