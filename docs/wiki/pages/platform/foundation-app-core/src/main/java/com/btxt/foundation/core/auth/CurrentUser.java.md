# platform/foundation-app-core/src/main/java/com/btxt/foundation/core/auth/CurrentUser.java

- sha256: d85984ae6fc86c2018e2ff438c1b2998ed5eba60424a6baad0ae849c045f4709
- category: code
- loc: 14
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

从 Spring Security 的 `Authentication` 中提取当前登录用户的数值 id：强制转换为 `JwtAuthenticationToken`，读取 JWT `sub` 并解析为 `long`。

## 关键实现

- 工具类形态（L6-L9）：`final class` + 私有构造，静态方法，不可实例化。
- `id(Authentication)`（L11-L13）：一次强制类型转换（L12）后 `Long.parseLong(getToken().getSubject())`。
- 无空值判断、无类型判断、无异常包装：非 JWT 认证、匿名认证或 subject 非数字都会直接抛出 `ClassCastException`/`NumberFormatException`。

## 依赖与契约

依赖 `org.springframework.security.core.Authentication` 与 `JwtAuthenticationToken`（资源服务器 Bearer 认证产物）。调用方为需要当前用户 id 的控制器与服务（如 `WalletController.wallet`）。隐含契约：令牌的 `sub` 必须是十进制长整型字符串，这与 `JwtIssuer` 中 `subject(Long.toString(user.id()))` 的设置严格对应，任一侧改动都会在运行期炸裂。

## 风险与边界

- 无防御式判断：认证为空或类型不符时抛出的是未受检异常，最终表现为 500 而非 401。
- subject 解析失败（非数字）同样转为 500，客户端拿到与认证无关的错误码。
- 仅提供 id，不提供用户名/角色，其他 claim 的读取必须另行实现，容易产生多处不一致的解析逻辑。
- 未发现其他显式风险。
