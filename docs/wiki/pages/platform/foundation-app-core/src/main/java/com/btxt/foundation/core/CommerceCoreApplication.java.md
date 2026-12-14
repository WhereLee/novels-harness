# platform/foundation-app-core/src/main/java/com/btxt/foundation/core/CommerceCoreApplication.java

- sha256: 3cd421dbaf1be75af7c1dcc5800043262e0ddcd2064bb23c112f56916a636d10
- category: code
- loc: 14
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

交易核心应用的 Spring Boot 启动入口：声明组件扫描范围与定时任务开关，并以 `main` 方法启动上下文。

## 关键实现

- 注解（L7）：`@SpringBootApplication(scanBasePackages = "com.btxt.foundation")`——扫描范围覆盖整个 `com.btxt.foundation` 前缀，而不只是本模块包。
- 调度（L8）：`@EnableScheduling`，使 `@Scheduled` 任务（订单超时、活动状态轮询）获得调度基础设施。
- 入口（L11-L13）：`SpringApplication.run(CommerceCoreApplication.class, args)`，不注入任何自定义初始化逻辑。
- 包名（L1）：`com.btxt.foundation.core`，与模块目录 `foundation-app-core` 不对应。

## 依赖与契约

依赖 Spring Boot 自动配置与 `spring-boot-starter` 体系；`scanBasePackages` 决定哪些 bean（account/catalog/wallet/order/payment/quota/flashsale/common 各模块）会被装配，因此本模块必须在运行时依赖这些模块的类路径。`@EnableScheduling` 是所有 `@Scheduled` 任务生效的前提；未配置 `@EnableAsync`、未自定义 `TaskScheduler`，调度线程池使用框架默认值。

## 风险与边界

- 扫描整个 `com.btxt.foundation` 前缀，会把 gateway 模块的组件也纳入候选（若在类路径上），可能造成意外装配与端口/路由冲突。
- 未排除 `DataSourceAutoConfiguration`（与网关启动类相反），因此必须提供数据源配置，否则启动失败。
- 调度线程池规模、任务异常策略未在此声明，全部依赖默认行为。
- 未发现其他显式风险。
