# platform/foundation-app-gateway/src/main/java/com/btxt/foundation/gateway/InternalSecrets.java

- sha256: 98db7e6d181030eff98926a30dbec65c72fd67ae1c175daf0bb0262a6839357c
- category: code
- loc: 24
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

网关侧内部 HMAC 密钥（`BOOKFRIEND_INTERNAL_AUTH_SECRET`）的启动守卫辅助：把占位值判定委托给 common 模块的 `DevSecrets`，本类只保留网关专属的失败文案与异常构造。

## 关键实现

- 类形态（L10-L13）：包级私有 `final` 类 + 私有构造，静态工具语义，不外泄到其他包。
- `isDevPlaceholder`（L15-L17）：直接 `return DevSecrets.isPlaceholder(secret)`，无额外分支。
- `prodGuardFailure`（L19-L23）：构造固定文案的 `IllegalStateException`，文案指明"生产环境必须设置 BOOKFRIEND_INTERNAL_AUTH_SECRET，禁止使用空白或开发占位值（dev-secret/change-me/dev-only*）"（L21-L22）。
- 类注释（L5-L9）说明职责边界：prod profile 下空白/公开 dev 值/`dev-only*` 前缀一律启动失败；大小写归一由 `DevSecrets` 负责。

## 依赖与契约

依赖 `com.btxt.foundation.common.security.DevSecrets`（同模块 common 的 `security` 包）。调用方为网关启动流程/配置装配类：它们负责读取环境变量并在 prod profile 下调用本类判定，命中则抛出本类返回的异常终止启动。判定本身无状态、无缓存。

## 风险与边界

- 本类只是判定与文案的容器：真正的启动断言（profile 判断、读取环境变量、抛出时机）不在本文件，缺少调用方时不会产生任何保护。
- 包级私有可见性使该类只能在 gateway 包内复用，core 侧若有同类需求必须各自实现，容易出现两套文案。
- 文案中硬编码了三个占位值名称，若 `DevSecrets` 的名单扩充，错误提示会与实际判定不一致。
- 未发现其他显式风险。
