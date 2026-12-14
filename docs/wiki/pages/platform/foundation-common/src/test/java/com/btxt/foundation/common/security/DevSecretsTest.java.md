# platform/foundation-common/src/test/java/com/btxt/foundation/common/security/DevSecretsTest.java

- sha256: 6ab149818297685cdb785a1ad1fda2f13acf98a9ad0bebd590dfe10afe215a32
- category: test
- loc: 31
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

G0-O：锁定 `DevSecrets.isPlaceholder` 的判定口径——先 trim 再 `Locale.ROOT` 小写，空串与 `dev-secret`/`change-me`/`dev-only*` 视为占位值，供 core 与网关的 prod 启动守卫共用（L8 类注释）。

## 关键实现

- `placeholderValuesAreRejected`（L11-L17）：参数化 11 例，含 `""`、单空格、三空格、`dev-secret`、`change-me`、`dev-only-0123456789`、前后带空格的 `  dev-secret  `，以及大写/混合大小写变体 `DEV-SECRET`、`Change-Me`、`DEV-ONLY-0123456789`、`  DeV-OnLy-x  `；全部断言 `isPlaceholder(value)` 为 true。
- `strongOrNonPlaceholderValuesPass`（L19-L25）：7 例反例——强密钥 `prod-secret-0123456789abcdef`，以及"含但不等同"的 `dev-secret-rotated-v2`、`change-me-later-please`、`dev-secretx`、`xdev-only-0123`、`devonly`、`dev- only`；全部断言为 false，即用前缀/精确匹配而非子串包含，避免把轮换后的合法密钥误判。
- `nullIsPlaceholder`（L27-L30）：`null` 视为占位值，避免守卫用 `String` 判空时对 null 分支不一致。

## 依赖与契约

只依赖 `com.btxt.foundation.common.security.DevSecrets.isPlaceholder(String)` 这一个静态方法，无 Spring、无容器、无网络。契约含义有两层：其一"空/空白即缺失"，其二"三个公开 dev 前缀 + 精确值大小写不敏感"。此口径被 core 的 `InternalHmacFilter`/`SecurityConfig` 与网关的 `GatewaySecurityConfig`/`CoreInternalClient` 复用，因此本测试是跨模块守卫一致性的单点口径锚。

## 风险与边界

- 反例 `dev- only`（含空格）通过，说明判定不做内部空白归一化；若上游改为先剔除全部空白，本用例会先失败——属有意锁定行为的断言。
- 未覆盖非 ASCII 同形字符（如全角 `ｄｅｖ-ｓｅｃｒｅｔ`）与 Unicode 空白。
- 未覆盖极长字符串、含 NUL 等异常输入。
- 该测试只锁定函数行为，不证明各模块守卫都调用它（跨模块一致性需靠各模块自己的 prod 用例）。
