# platform/foundation-account/src/main/java/com/btxt/foundation/account/domain/User.java

- sha256: e668a7d98d52562e5f8a1670a71e9381e05b04831b993690a39248bab3ad7a2c
- category: code
- loc: 16
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

账号聚合的领域读模型：以 `record` 表达用户标识、用户名、口令散列、显示名、角色、状态、强制改密标记与登录/创建/更新时间。

## 关键实现

- 标识与凭据（L6-L8）：`id`、`username`、`passwordHash`（散列，不是明文；具体算法不在本文件）。
- 展示与授权（L9-L11）：`displayName`、`role`（`Role` 枚举 `USER/ADMIN`）、`status`（`UserStatus` 枚举 `ACTIVE/DISABLED`）。
- 强制改密（L12）：`mustChangePassword` 布尔，直接映射为 JWT claim 供过滤器使用。
- 时间（L13-L15）：`lastLoginAt`（可空）、`createdAt`、`updatedAt`。

## 依赖与契约

依赖 `java.time.LocalDateTime` 与同包 `Role`、`UserStatus`。被 `JwtIssuer.issue(User)` 读取 `id/username/role/mustChangePassword` 生成令牌，因此这四个字段是认证契约的一部分。字段与 `AccountMapper` 的列别名对应，散列值不得出现在任何 API 响应中（由控制器裁剪，本文件不保证）。

## 风险与边界

- `passwordHash` 与业务字段同处一个记录，若被直接序列化返回会造成凭据泄露，防护依赖上层视图转换。
- `mustChangePassword` 为基本类型布尔，映射到数据库时若列可空需小心 null 处理（本文件不含映射语句）。
- 状态 `DISABLED` 的生效时机不在本类型表达，令牌签发后禁用不会即时失效。
- 口令强度与散列算法均未在本文件体现，未发现其他显式风险。
