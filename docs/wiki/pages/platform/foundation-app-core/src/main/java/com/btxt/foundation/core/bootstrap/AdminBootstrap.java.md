# platform/foundation-app-core/src/main/java/com/btxt/foundation/core/bootstrap/AdminBootstrap.java

- sha256: a756814da66be3f210191cf587cbf16de8574e5e2543cc979be7ac6de4274289
- category: code
- loc: 36
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

启动期管理员引导：应用启动完成后，若配置提供了管理员用户名与密码、且系统中尚不存在任何管理员，则创建首个管理员账号（初始状态要求改密），否则什么都不做。

## 关键实现

- 组件声明（L11-L12）：`@Component` 实现 `ApplicationRunner`，在容器刷新完成后执行一次。
- 配置键（L21-L22）：`btxt.auth.bootstrap-admin.username`、`btxt.auth.bootstrap-admin.password`，默认均为空串。
- 前置判断（L30-L32）：用户名或密码为空白直接返回；`accounts.anyAdminExists()` 为真也直接返回。
- 创建（L33）：`accounts.registerBootstrapAdmin(username, password)`，密码强度校验与角色赋值在 `AccountService` 内部，本文件不校验。
- 日志（L34-L35）：仅打印用户名与"must change password"提示，不打印密码。

## 依赖与契约

依赖 `AccountService.anyAdminExists()` 与 `registerBootstrapAdmin(rawUsername, rawPassword)`（同模块 account 域），通过 `@Value` 注入两个配置键。要求用户名/密码以环境变量或外部配置注入；该 runner 不声明执行顺序，与其他 `ApplicationRunner` 的先后关系未定义。

## 风险与边界

- 阈值是"存在任一管理员即跳过"：已有管理员时再改配置不会创建新管理员，也不会报错，容易造成配置静默失效。
- 密码来自配置文件/环境变量，属于明文注入点；本文件不做强度校验、不限制重试。
- 多实例同时启动存在竞态：两个实例都判断"无管理员"后都会尝试创建，唯一性只能靠数据库约束兜底。
- 创建失败会以异常抛出并中断启动，本文件无 try/catch。
