# platform/foundation-account/src/main/java/com/btxt/foundation/account/service/AccountService.java

- sha256: b658e5b0de9241cde43646c67f35b36586617e67b2d91436164b0d5a7cb5a6c0
- category: code
- loc: 116
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

账户服务：用户注册（普通用户与启动管理员）、凭证认证、修改密码与查询；负责用户名字符集、密码强度校验、BCrypt 编码与重复用户名冲突翻译，修改密码后吊销全部刷新令牌。

## 关键实现

- 规则常量（L19-L21）：用户名 `^[A-Za-z0-9_]{3,32}$`；密码长度 10-72（72 对应 BCrypt 输入上限）。
- `register`（L36-L47）：用户名 trim 后匹配规则，弱则抛 `WeakPasswordException`（L39-L41）；`validatePassword`；displayName 缺省用用户名；以 `Role.USER`、`mustChangePassword=false` 落库并回读。
- `registerBootstrapAdmin`（L49-L58）：同规则校验，角色 `Role.ADMIN` 且 `mustChangePassword=true`（L56）。
- `authenticate`（L60-L70）：用户不存在、状态非 ACTIVE、密码不匹配三者统一抛 `InvalidCredentialsException`（L63-L65）；成功后 `touchLastLogin` 并回读最新行。
- `changePassword`（L72-L85）：先校验当前密码（L74-L78），新密码强度校验且不得与旧密码相同（L80-L82），更新哈希并把 `mustChangePassword` 复位为 false（L83），随后 `refreshTokens.revokeAll`。
- `insert`（L95-L103）：`DuplicateKeyException` 翻译为 `AccountConflictException("用户名已存在")`。
- `validatePassword`（L105-L115）：长度区间外或不同时含字母与数字即拒绝。

## 依赖与契约

依赖 `UserMapper`（acct_users）、`PasswordEncoder`（SecurityConfig 提供 BCrypt(12)）、`RefreshTokenService.revokeAll`、`Clock`。异常类型来自 `AccountExceptions`，由 `ApiExceptionHandler` 映射为 409/401/422/403。

## 风险与边界

- 登录失败不区分用户不存在与密码错误（L63-L65），但同样不做失败计数/锁定，暴力破解防护不在此层。
- 密码强度仅要求字母+数字（L110-L114），无特殊字符或字典校验。
- 用户名唯一性依赖数据库唯一约束（L100-L102），本文件无显式唯一索引声明。
