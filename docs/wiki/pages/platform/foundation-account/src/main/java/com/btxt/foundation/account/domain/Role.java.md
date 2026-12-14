# platform/foundation-account/src/main/java/com/btxt/foundation/account/domain/Role.java

- sha256: af0fdd1ba813e639becd028d920ce9d82192c4c92a2fd83d6b28cdd14a7b49cd
- category: code
- loc: 6
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

用户角色枚举：仅定义 `USER` 与 `ADMIN` 两个常量，作为 `User.role` 的取值集合与鉴权判定依据，无字段、无方法、无显示名。

## 关键实现

- 枚举声明（L3）：`public enum Role`，包 `com.btxt.foundation.account.domain`（L1）。
- 常量（L4-L5）：`USER`（普通用户）、`ADMIN`（管理员），各占一行，无附加注解。
- 无构造器与成员：角色不携带权限集合，权限差异需在安全配置中按名字判断。

## 依赖与契约

无 import。被 `User` 记录（L11）作为 `role` 字段类型，并被 `JwtIssuer.issue` 转为单元素 claim：`roles = List.of(user.role().name())`（`JwtIssuer` L35）。因此本枚举的常量名会进入 JWT，并成为资源服务器端的权限判断依据（Spring Security 的角色前缀映射规则由安全配置决定，本文件不体现）。`AccountService.registerBootstrapAdmin` 创建的账号应被赋予 `ADMIN`，赋值逻辑不在本文件。

## 风险与边界

- 只有两级角色，无法表达只读/运营等中间权限，扩展需改枚举并同步令牌 claim 与安全配置。
- 权限粒度只到角色名，本类型不提供任何权限方法，越权判定完全依赖外部配置。
- 常量名进入 JWT claim，改名会立即使既有令牌的鉴权失效。
- 未发现显式安全风险。
