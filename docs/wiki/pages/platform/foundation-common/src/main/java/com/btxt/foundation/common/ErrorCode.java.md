# platform/foundation-common/src/main/java/com/btxt/foundation/common/ErrorCode.java

- sha256: edc1bf2808018afcaaeead2ed45d340f3d9861e9501e1449eacfca9c2a0e01e2
- category: code
- loc: 30
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

全局错误码枚举：定义对外 API 与内部流程共用的 26 个错误标识，作为 `ApiError.code` 的取值集合；不含 HTTP 状态、文案或映射表。

## 关键实现

- 枚举声明（L3）：`public enum ErrorCode`，无字段、无方法、无构造器。
- 请求/校验类（L4-L5、L15、L17）：`BAD_REQUEST`、`CLIENT_MESSAGE_ID_REQUIRED`、`VALIDATION_FAILED`、`RATE_LIMITED`。
- 账号类（L6-L11）：`USERNAME_TAKEN`、`REGISTRATION_CLOSED`、`PASSWORD_CHANGE_REQUIRED`、`TOKEN_REUSE`、`UNAUTHORIZED`、`AUTH_FAILED`。
- 资源与状态类（L12-L16）：`FORBIDDEN`、`NOT_FOUND`、`STATE_CONFLICT`、`SESSION_BUSY`、`USE_COMMERCE_UPLOAD`。
- 额度/钱包类（L12、L21-L22）：`INSUFFICIENT_CREDITS`、`REFUND_LOT_USED`、`REFUND_INSUFFICIENT_AVAILABLE`。
- 抢购类（L18-L20）：`UPLOAD_TOO_LARGE`、`SOLD_OUT`、`LIMIT_REACHED`、`NOT_ACTIVE`。
- 系统类（L23-L26）：`INTERNAL`、`UPSTREAM_ERROR`、`UNAVAILABLE`、`UPSTREAM_TIMEOUT`。
- 组件计数（L4-L29）：共 26 个常量，顺序即声明顺序，末尾无分号与附加方法。

## 依赖与契约

无 import。被 `core.web.ApiExceptionHandler` 用于构造 `ApiError`（HTTP 状态在该处理器内逐用例指定），并被 `ApiError.of` 的签名接收。`CLIENT_MESSAGE_ID_REQUIRED`、`SESSION_BUSY`、`USE_COMMERCE_UPLOAD` 等偏协议语义的码说明错误集合同时服务于幂等与上传路由场景。

## 风险与边界

- 枚举与 HTTP 状态之间没有映射表，对应关系散落在异常处理器，新增常量不会被编译器强制要求映射，可能静默落到默认 500。
- `ApiError.of` 用 `code.name()` 同时填充 code 与 message（见 `ApiError` L6），因此本枚举的常量名会直接出现在 message 字段。
- 命名粒度不均（既有 `BAD_REQUEST` 也有 `USE_COMMERCE_UPLOAD` 这类场景码），客户端按 code 分支时需覆盖全部取值。
- 未发现显式风险（除映射外置带来的漂移可能）。
