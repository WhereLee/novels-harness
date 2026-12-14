# platform/foundation-account/pom.xml

- sha256: 4851b1b3322605f9ed35ebeb93d80db5cae54dd501f3c0924fadf1c02ffeea53
- category: config
- loc: 34
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

账号域模块 POM：在 foundation-common 之上补充 MyBatis 与 Spring Security 加密库，承载用户、刷新令牌等账号能力的编译单元。

## 关键实现

- 内部依赖（L14-L18）：`foundation-common`，`${project.version}`。
- 持久层（L19-L23）：mybatis-spring-boot-starter 4.1.0，显式版本。
- 口令加密（L24-L27）：`org.springframework.security:spring-security-crypto`（无版本，BOM 管理），对应 `BCryptPasswordEncoder` 之类散列能力的使用场景。
- 测试（L28-L32）：spring-boot-starter-test（test）。
- 无 build 段：不打可执行 jar，仅作为库被 app-core/contract 引用。

## 依赖与契约

依赖方向 account → common，无反向引用；app-core 与 contract 均依赖本模块。本模块配套的 schema 是 `V1__account.sql`（acct_users、acct_refresh_tokens），表名前缀 `acct_` 与包名对应。由于只引 spring-security-crypto 而非完整 security starter，本模块内不含过滤器链装配，安全编排在 app-core 的 SecurityConfig。

## 风险与边界

- 只引入 crypto 子模块，若在账号域内直接使用 `SecurityContextHolder`/认证过滤器类型会编译失败，需上移到 app-core。
- mybatis starter 版本与 common 重复声明（同为 4.1.0），两处需同步修改。
- 未声明 validation，账号入参校验注解只能放在 app-core 层；未发现其他显式风险。
