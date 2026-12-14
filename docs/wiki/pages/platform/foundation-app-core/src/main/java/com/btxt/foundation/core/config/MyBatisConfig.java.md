# platform/foundation-app-core/src/main/java/com/btxt/foundation/core/config/MyBatisConfig.java

- sha256: 7c7ed07adfbd90b24c4fd2be921b3c1c14eca90d5bd1423b0abd129e7612c4e7
- category: code
- loc: 10
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

MyBatis 映射器扫描配置：按注解而非包名逐一声明，把 `com.btxt.foundation` 下所有标注 `@Mapper` 的接口注册为 Spring bean。

## 关键实现

- 配置类（L7-L9）：`@Configuration`，空类体，仅承载注解。
- 扫描声明（L8）：`@MapperScan(basePackages = "com.btxt.foundation", annotationClass = Mapper.class)`。
- 双条件（L8）：基包覆盖 account/catalog/wallet/order/payment/quota/flashsale/common 全部模块，`annotationClass` 限定为 `org.apache.ibatis.annotations.Mapper`。
- 结果：只有显式标注 `@Mapper` 的接口才被注册，未标注的接口即使位于包内也不会成为 bean。

## 依赖与契约

依赖 `org.mybatis.spring.annotation.MapperScan` 与 MyBatis 的 `Mapper` 注解。该配置只在扫描到本类（`com.btxt.foundation.core` 包）的进程中生效，即 core 应用；网关启动类 `QuotaGatewayApplication` 只扫 `gateway` 包并排除数据源，因此网关不会注册任何 Mapper。所有持久层接口（`BookMapper`、`PayLedgerMapper` 等）依赖本类完成注册。

## 风险与边界

- 单一 `basePackages` 横跨所有业务模块，任何模块新增 Mapper 都会进入同一 `SqlSessionFactory`，模块间边界在持久层不可见。
- 使用注解过滤意味着遗漏 `@Mapper` 的接口不会报错，而是在注入点以 `NoSuchBeanDefinition` 失败，定位成本较高。
- 本类不含 `SqlSessionFactory`、事务管理器、类型别名等配置，全部依赖 Spring Boot 自动配置的默认值。
- 未发现其他显式风险。
