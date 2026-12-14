# src/bookfriend/harness/tools/pipeline.py
- sha256: 3ae93d8c15d19a8afa09dac2071d67c10e83acfdf08c68c7e1e5ef77ba40e746
- category: code
- loc: 799
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 工具调用管线：从 ToolCallBlock 到 ToolResult 的完整流程，覆盖工具查找、参数解析与 schema 校验、审批、超时、取消、输出校验与渲染。
- 负责并发模式分类（parallel/exclusive），供上层决定并行调度。
- 统一把各类失败（未知工具、参数错误、审批拒绝、超时、中止、非法输出）转换为错误 ToolResult。

## 关键实现
- `_AbortTracker`（L83-L143）：同时订阅 caller 与 deadline 两个 CancelToken，记录谁先触发；`timeout_won`/`caller_won` 兼容仅凭 token 状态判定的回退路径；`close` 移除回调。
- `PreparedToolCall`（L146-L149）：prepare 成功后携带 ToolExecution 与可选 call_view。
- `prepare`（L175-L253）：要求输入为 ToolCallBlock；查注册表失败/未找到返回 UNKNOWN_TOOL；`parse_tool_arguments` + `freeze_json(snapshot_json(...))` 解析参数，异常或 `validate_schema_value` 违规返回 INVALID_ARGS；构造 ToolExecution 后执行取消检查、`_pre_execute` 决策（allow/deny/ask/cancel），ask 分支走 `_resolve_approval`；最后生成 call_view 返回。
- `execution_mode`（L255-L263）与 `execution_mode_for`（L265-L282）：definition.concurrency_safe 为 None 或异常一律 exclusive。
- `dispatch`（L284-L486）：检查 caller 已取消；若配置 source_registry，工具必须仍是注册表中同一对象否则 UNKNOWN_TOOL；checkpoint 回调失败返回 TOOL_ERROR；按 timeout_s 建 deadline token 与 tracker、上下文；无超时直接执行，有超时走 `_run_with_timeout`；捕获 `_BodyAborted`（区分是否已调用）与 `_BodyTimeout`；成功后依次 `snapshot_json`、输出 schema 校验、`freeze_json`、render（必须返回 TextBlock）、可选 presentation_meta，每个失败路径都经 `_output_failure` 归属超时或 INVALID_TOOL_OUTPUT；最后组装 ToolResult 并 `_finish`；finally 关闭 tracker、dispose deadline。
- `abort_before_dispatch`（L488-L494）与 `internal_failure`（L496-L503）：TOOL_ABORTED_BEFORE_DISPATCH 与异常归一。
- `_pre_execute`（L505-L539）：无回调默认 allow；回调异常、非 PreToolDecision、kind 非 allow/deny/ask/cancel 均归为 TOOL_DENIED。
- `_resolve_approval`（L541-L616）：无审批器返回 APPROVAL_UNAVAILABLE；可记录 asked 审计 id；审批器异常或非法返回值归一为 unavailable；decided 审计失败也返回 APPROVAL_UNAVAILABLE；allow_once 返回 None 放行，cancelled 且 caller 已取消时返回中止，其余映射 rejected/cancelled/unavailable 错误。
- `_finish`（L637-L679）：调用 post_execute 获取附加上下文与 concludes_turn（仅非错误结果生效）；无 present_result 直接 replace；present_result 抛错或返回非法视图则置 None。
- `_present_call`（L681-L692）：present_call 异常或返回非白名单视图时返回 None。
- `_combine`（L695-L701）：无 token 新建 CancelToken，单 token 直用，多 token 用 `CancelToken.combine`。
- `_run_with_timeout`（L704-L740）：先检查两个 token；单线程执行器 submit 后 `future.result(timeout)`；超时后若 future 已完成则取真实结果/异常；否则触发 deadline 取消并等待 body 静默，caller 获胜返回 `_BodyAborted(True)`，否则 `_BodyTimeout`；finally 等执行器关闭。
- 辅助：`_failure`（L743-L750）、`_timeout_result`（L753-L763）、`_aborted_result`（L766-L773）、`_safe_message`（L776-L785）、`_approval_id`（L788-L792）、`_audit_outcome`（L795-L796）。

## 依赖与契约
- imports：`..llm.cancel`（CancelReason/CancelToken）、`..llm.types`（TextBlock/ToolCallBlock）、`.approval` 决策类型、`.errors` 错误码、`.presentation` 视图白名单、`.registry.ToolRegistry`、`.schema` 四函数、`.types` 结果工具。
- 错误码全套（UNKNOWN_TOOL、INVALID_ARGS、TOOL_TIMEOUT、TOOL_ABORTED、INVALID_TOOL_OUTPUT、APPROVAL_* 等）是调用方分支依据。
- 与审批审计 ApprovalAudit.asked/decided 的返回值约定：asked 必须返回非空字符串 id。

## 风险与边界
- 超时是协作式的：线程内执行体必须响应 CancelToken，否则 `future.result()` 二次等待可能长期阻塞（L730-L733 无额外超时）。
- 每次带超时调用创建并关闭一个 ThreadPoolExecutor，高频工具调用有线程创建开销。
- `_AbortTracker` 的 timeouts 判定依赖回调时序；两 token 同时取消时 first 决定归因，归因只影响错误码不影响取消事实。
- render 结果只接受 TextBlock（L433-L439），图片/结构化块无法通过本管线。
- `dispatch` 中 `_finish` 可能被多次调用（超时与成功竞态，L477-L482），post_execute 因此可能被重复触发。
