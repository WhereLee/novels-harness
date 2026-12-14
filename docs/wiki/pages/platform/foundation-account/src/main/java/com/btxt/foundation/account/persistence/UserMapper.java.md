# platform/foundation-account/src/main/java/com/btxt/foundation/account/persistence/UserMapper.java

- sha256: 7ff7f3324958d6cc657a4ac826aaa4f1ab9271988280b8498e02a9782c54f77b
- category: code
- loc: 62
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

用户表 MyBatis 注解 Mapper：维护 `acct_users`，提供按名/按 id 查询、管理员计数、插入、登录时间刷新与密码更新；并额外提供 Optional 形式的按名查询默认方法。

## 关键实现

- `COLUMNS`（L15-L19）：id/username/passwordHash/displayName/role/status/mustChangePassword/lastLoginAt/createdAt/updatedAt。
- `findByUsername`（L21-L22）与 `findById`（L24-L25）：单行查询，未命中返回 null。
- `countAdmins`（L27-L28）：统计 role='ADMIN' 的用户数，供启动管理员引导判断。
- `insert`（L30-L43）：写入用户名、BCrypt 哈希、显示名、角色/状态字面量、改密标志与时间戳；不含 id（自增）。
- `touchLastLogin`（L45-L46）：只更新 last_login_at 与 updated_at。
- `updatePassword`（L48-L57）：同时写密码哈希与 must_change_password 标志。
- `findOptionalByUsername`（L59-L61）：default 方法包装 Optional。

## 依赖与契约

依赖表 `acct_users`；由 `AccountService` 调用。唯一性契约：`username` 唯一，`AccountService.insert` 依赖 DuplicateKeyException 捕获冲突。角色/状态以字符串字面量存储，枚举映射由 MyBatis 完成。

## 风险与边界

- 无删除或禁用方法，用户状态只能通过其他途径修改（本文件未覆盖）。
- `updatePassword` 不校验旧值（L48-L57），旧密码校验只在服务层进行。
- 查询无分页/模糊查询能力，列表类需求不在此 Mapper 范围。
