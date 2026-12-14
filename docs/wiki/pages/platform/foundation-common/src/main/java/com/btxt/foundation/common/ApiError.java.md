# platform/foundation-common/src/main/java/com/btxt/foundation/common/ApiError.java

- sha256: 6b08e74471d2e50e383f1b30ecec3ed8b0455fe88a3cb00ffda4257b2438a5fc
- category: code
- loc: 8
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

统一错误响应体：以 `record` 定义 `code`、`message`、`detail`、`requestId` 四个字段，并提供从 `ErrorCode` 枚举快速构造实例的静态工厂。

## 关键实现

- 结构（L3）：`record ApiError(String code, String message, String detail, String requestId)`，四个组件即 JSON 字段名。
- 工厂 `of`（L5-L7）：签名接收 `ErrorCode code, String detail, String requestId`。
- 字段填充（L6）：`new ApiError(code.name(), code.name(), detail, requestId)`——`code` 与 `message` 都用枚举常量名填充。
- 未填字段：工厂不接收 message，因此 message 恒等于 code；也无重载可单独指定 message。

## 依赖与契约

依赖同包 `ErrorCode` 枚举（同包 `com.btxt.foundation.common`）。调用方为 `core.web.ApiExceptionHandler`，由它决定 HTTP 状态码并调用本工厂；`requestId` 用于与请求链路关联，取值来源在处理器侧。字段名与手写错误响应需保持一致（`MustChangePasswordFilter` 手写 JSON 使用同一组四字段名）。

## 风险与边界

- `message` 被固定为枚举名（如 `VALIDATION_FAILED`），实际是机器码而非人类可读文案；若前端把 message 直接展示给用户，会暴露英文枚举串。
- 工厂无重载，需要自定义 message 时只能绕过 `of` 直接 `new ApiError(...)`，容易出现两种构造风格并存。
- 四个字段均允许 null（record 不校验），`requestId` 可为空串或 null，客户端需容忍。
- 未发现除上述语义问题外的显式风险。
