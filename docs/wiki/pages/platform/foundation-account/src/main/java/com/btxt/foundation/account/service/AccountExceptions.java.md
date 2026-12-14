# platform/foundation-account/src/main/java/com/btxt/foundation/account/service/AccountExceptions.java

- sha256: 5641a2231ad1f22ffe77b519eb253f393d895f374451aba5d624ce31459d08bf
- category: code
- loc: 37
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

账号域的业务异常容器类：以静态嵌套类集中声明 5 种账号相关失败场景，全部继承 `RuntimeException`，供服务层抛出、由 Web 层集中翻译为 HTTP 错误。

## 关键实现

- 容器（L3-L6）：`final class` + 私有构造，纯命名空间，不持有状态。
- `AccountConflictException`（L8-L12）：携带调用方 message，用于用户名等唯一性冲突。
- `InvalidCredentialsException`（L14-L18）：无参构造，固定文案"用户名或密码错误"。
- `WeakPasswordException`（L20-L24）：携带 message，用于密码强度不足。
- `TokenReuseException`（L26-L30）：无参，固定文案"刷新令牌已被使用，已撤销整个令牌族"。
- `RegistrationClosedException`（L32-L36）：无参，固定文案"注册已关闭"。

## 依赖与契约

不含 import，仅依赖 JDK。异常类型由 `AccountService` 抛出，并在 `core.web.ApiExceptionHandler` 中分别映射（用户名冲突→409、认证失败→401、令牌重用→401、输入不合法→422、注册关闭→403）。固定文案会成为对外 message，无参异常无法携带具体字段信息。

## 风险与边界

- 全部为受检以外的 `RuntimeException`，编译器不强制处理；漏挂映射会退化为 500。
- 异常本身不含错误码字段，HTTP 状态与 code 的对应关系完全外置在集中处理器，新增异常需同步改两处。
- 固定中文文案被写死在构造函数中，无法按上下文定制（如区分用户名不存在与密码错误）。
- 未发现显式安全风险；但 `InvalidCredentialsException` 的固定文案是防止用户枚举的设计结果，改文案需谨慎。
