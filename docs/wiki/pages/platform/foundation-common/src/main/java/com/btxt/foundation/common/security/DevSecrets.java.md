# platform/foundation-common/src/main/java/com/btxt/foundation/common/security/DevSecrets.java

- sha256: a117c3fd5bab82397ad0083e79a95b71ce8fcf56c047b8cbba2b3f067f1b1502
- category: code
- loc: 34
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

开发占位密钥的统一判定口径（类注释 L6-L11）：供 core 与 gateway 的生产启动守卫共用，把"空白、`dev-secret`、`change-me`、`dev-only*` 前缀"都视为不可用于生产的占位值。

## 关键实现

- 常量（L15-L17）：`DEV_ONLY_PREFIX = "dev-only"`；`PUBLIC_PLACEHOLDERS = {dev-secret, change-me}`。
- 工具类形态（L12、L19-L20）：`final` 类 + 私有构造，静态方法。
- `isPlaceholder`（L28-L33）：null 先归一为空串，再 `trim().toLowerCase(Locale.ROOT)`（L29）。
- 判定三分支（L30-L32）：空串、命中公开占位集合、或以 `dev-only` 开头，任一成立即返回 true。
- 大小写不敏感由 `Locale.ROOT` 小写实现（类注释 L10 说明这是对大小写漏洞的修复）。

## 依赖与契约

仅依赖 JDK（`Locale`、`Set`）。被 `gateway.InternalSecrets.isDevPlaceholder` 委托调用，进而驱动网关与 core 的生产 profile 启动断言。返回 true 的语义是"prod 下必须拒绝启动"，本类只做判定，不负责抛异常或读取配置。

## 风险与边界

- 纯黑名单匹配：不含长度/熵/字典检查，`prod-secret-123` 之类的弱值会被判为合法。
- 前缀匹配无边界，`dev-onlyness` 一类合法值也会被误判为占位值。
- 归一化只做 trim 与小写，不处理引号、全角字符等常见配置录入失误。
- 仅覆盖 JVM 侧字符串比较，无法约束密钥的实际强度或来源（密钥库/环境变量）是否合规。
