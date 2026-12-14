# platform/foundation-contract/src/test/java/com/btxt/foundation/contract/ModuleBoundaryTest.java

- sha256: 9c12f4c341bab86aa0266d794dcfdb56fd41b5a11fe4bab06cdb3db2ece0481a
- category: test
- loc: 61
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

用 ArchUnit 固化模块依赖方向：`common` 不依赖任何业务域，`account` 是叶子，`wallet` 与 `catalog` 不得向上依赖订单/支付/秒杀/额度等上层域。

## 关键实现

- `@AnalyzeClasses(packages = "com.btxt.foundation")`（L9）：扫描整个平台包，规则作用域覆盖所有模块。
- `DOMAINS`（L12-L20）：七个业务域包 `account`、`catalog`、`wallet`、`order`、`payment`、`flashsale`、`quota` 的 `..` 模式列表，作为"业务域"的统一口径。
- `common_does_not_depend_on_domains`（L22-L26）：`common..` 不得依赖 `DOMAINS` 任一包，保证通用层可被所有层复用。
- `account_is_a_leaf`（L28-L38）：`account..` 不得依赖其余六个域，故账户只能被依赖。
- `wallet_does_not_depend_upwards`（L40-L49）：`wallet..` 不得依赖 catalog/order/payment/flashsale/quota。
- `catalog_does_not_depend_upwards`（L51-L60）：`catalog..` 不得依赖 wallet/order/payment/flashsale/quota。
- 四条规则均加 `allowEmptyShould(true)`，避免某包在编译产物中为空时误报。

## 依赖与契约

依赖 `com.tngtech.archunit:archunit-junit5` 的 `@AnalyzeClasses`/`@ArchTest`，做字节码级依赖分析，不启动 Spring、不连库。契约含义是可依赖方向图：common ← 各域；account ← 其他域；wallet/catalog 位于底层，不得反向依赖上层编排域。新增域（如 `recon`、`core`）不在 `DOMAINS` 内，即不在本测试强制范围内。

## 风险与边界

- `allowEmptyShould(true)` 会让包名拼写错误或模块未进入测试类路径时规则空转通过，削弱保护。
- `order`/`payment`/`flashsale`/`quota` 之间没有互相约束，环依赖不会被发现。
- 只约束包级依赖，不限制同名层内具体类（如 service 直接 import 他域 mapper）。
- `core`、`recon` 等应用层包被排除在约束之外，越权依赖只能靠评审发现。
