# platform/foundation-account/src/main/java/com/btxt/foundation/account/domain/UserStatus.java

- sha256: 210f78d5a1817c01159eba082aeb58d722a23d2e77ace149fa7dc9df114109cf
- category: code
- loc: 6
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

用户账号状态枚举：仅定义 `ACTIVE` 与 `DISABLED` 两个常量，作为 `User.status` 的取值集合，用于表达账号可登录或被禁用。

## 关键实现

- 枚举声明（L3）：`public enum UserStatus`，包 `com.btxt.foundation.account.domain`（L1）。
- 常量（L4-L5）：`ACTIVE`（正常可用）、`DISABLED`（已禁用），逐行声明。
- 无字段、无方法、无注解：不携带"是否可登录"的方法，语义需由调用方按常量名判断。

## 依赖与契约

无 import。被 `User` 记录（L11）作为 `status` 字段类型引用；登录校验中"仅 `ACTIVE` 可通过"的规则在账号服务内实现（本文件不含该逻辑）。持久化侧以字符串存储，枚举名须与库中取值一致；禁用态是否影响已签发令牌，取决于资源服务器是否回查用户状态，本文件不体现。

## 风险与边界

- 两个状态没有中间态（如锁定/待验证），扩展需改枚举并同步所有判定点。
- 本枚举不携带行为方法，任何调用方都可能用 `!= DISABLED` 之类的弱判断，语义不统一。
- 改名会立即影响持久化数据与既有令牌的判定结果。
- 未发现显式安全风险。
