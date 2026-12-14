# src/bookfriend/harness/tools/errors.py
- sha256: 4f0e2e01f9ae2bba3fcb3229ed538915b81d4f7a2c0731e9596feba3546a24c0
- category: code
- loc: 91
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义 harness 工具运行时的结构化错误码常量与异常层级。
- 所有异常继承 ToolRuntimeError，携带 code 与 name，供结果实体化前的失败表达。
- 覆盖参数非法、未知工具、超时、中止、审批、组合与 schema 不受支持等场景。

## 关键实现
- 错误码常量（L5-L18）：INVALID_ARGS、UNKNOWN_TOOL、TOOL_ERROR、TOOL_TIMEOUT、TOOL_ABORTED、TOOL_ABORTED_BEFORE_DISPATCH、INVALID_TOOL_OUTPUT、TOOL_DENIED、APPROVAL_REJECTED、APPROVAL_CANCELLED、APPROVAL_UNAVAILABLE、TOOL_COMPOSITION_ERROR、DOMAIN_COMPOSITION_ERROR、UNSUPPORTED_SCHEMA。
- `ToolRuntimeError`（L21-L33）：message 走基类，记录 code（默认 TOOL_ERROR）与 name（默认类名）。
- `ToolSchemaError`（L36-L43）：接收违规列表并合并为消息，code 固定 UNSUPPORTED_SCHEMA，name 固定 JsonSchemaError。
- `ToolCompositionError`（L46-L48）/`DomainCompositionError`（L51-L55）：组合错误，code 分别为 TOOL_COMPOSITION_ERROR 与 DOMAIN_COMPOSITION_ERROR。
- `ToolInputError`（L58-L62）：领域执行器抛出的参数错误，code=INVALID_ARGS。
- `JsonSnapshotError`（L65-L67）：JSON 快照错误，复用 INVALID_ARGS。
- `__all__`（L70-L91）：导出全部常量与异常类。

## 依赖与契约
- 无外部依赖。
- 契约：错误码字符串是跨层协议值（会进入 tool/result 的 error.code），不得随意改名；异常 name 用于结果中的错误名。
- 被 tools/__init__.py 门面重导出。

## 风险与边界
- JsonSnapshotError 与 ToolInputError 共用 INVALID_ARGS，消费方无法仅凭 code 区分二者。
- UNSUPPORTED_SCHEMA 常量在 `__all__` 中导出但头文件列表中它由 ToolSchemaError 使用，注意其不在 L5-L17 逐项注释范围内。
- 未发现其他显式风险。
