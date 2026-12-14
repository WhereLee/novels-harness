# src/bookfriend/harness/tools/__init__.py
- sha256: a8f94ed84cf651814b8eac7010f0639f25ab24a6077ab7e6ba2c75a59796e50c
- category: code
- loc: 143
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 作为 harness 工具运行时的公共门面，集中重导出工具定义、注册表、流水线、批执行、审批、错误、schema 与展示类型。
- 以 `__all__` 固定对外 API 清单（L77-L143）。
- 本文件不含逻辑实现，仅做导入再导出。

## 关键实现
- 审批层（L3-L11）：ApprovalAudit、ApprovalDecision、ApprovalOutcome、ApprovalProvider、ApprovalRequest、PostToolDecision、PreToolDecision。
- 批执行（L12）：ToolBatchResult、execute_tool_batch。
- 错误层（L13-L33）：APPROVAL_CANCELLED、APPROVAL_REJECTED、APPROVAL_UNAVAILABLE、DOMAIN_COMPOSITION_ERROR、INVALID_ARGS、INVALID_TOOL_OUTPUT、TOOL_ABORTED、TOOL_ABORTED_BEFORE_DISPATCH、TOOL_COMPOSITION_ERROR、TOOL_DENIED、TOOL_ERROR、TOOL_TIMEOUT、UNKNOWN_TOOL 等常量，以及 JsonSnapshotError、DomainCompositionError、ToolCompositionError、ToolInputError、ToolRuntimeError、ToolSchemaError。
- 流水线与展示（L34-L55）：PreparedToolCall、ToolPipeline；presentation 的调用/结果视图与 FileDiff、FileLocation、ToolCallKind 等。
- 注册表与 schema（L56-L64）：ToolRegistry；assert_object_root、assert_supported_schema、freeze_json、parse_tool_arguments、snapshot_json、validate_schema_value。
- 类型（L65-L75）：ToolDefinition、ToolExecution、ToolFailure、ToolGuidance、ToolOutput、ToolResult、ToolRunContext 及 exception_failure、failure_result。

## 依赖与契约
- 依赖同包子模块 approval、batch、errors、pipeline、presentation、registry、schema、types。
- 契约：下游通过 `bookfriend.harness.tools` 导入；子模块名变更不应影响门面符号。

## 风险与边界
- 包初始化即导入全部子模块，任一导入失败会使整个工具层不可用。
- 重导出清单与子模块 `__all__` 的一致性依赖测试守护；未发现其他显式风险。
