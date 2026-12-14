# tests/test_harness_v1_03_pipeline.py
- sha256: 09460e59dd006a3f36ceb2e5b53e2d5da15215ab042cc46995d89f495db085db
- category: test
- loc: 606
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 `ToolPipeline` 的 prepare/dispatch 两段流程与 `ToolResult` 结构（L47-L76）。
- 验证参数解析、输出校验、渲染与展示回调的失败全部落为结构化错误码（L79-L201）。
- 覆盖超时、取消、审批三者的优先级与先到者胜出语义（L204-L473）。
- 用敌意字符串与畸形对象验证错误路径不可逃逸（L242-L312、L518-L536）。

## 关键实现
- `run`（L47-L55）先 `prepare`，若已返回 `ToolResult` 直接短路，否则 `dispatch`。
- `test_success_returns_canonical_value_content_and_message`（L64-L76）：`content[0].text` 为规范化 JSON，`to_message()` 类型为 `ToolResultMessage`。
- `test_invalid_arguments_do_not_execute_the_body`（L79-L86）：`{}` 缺必填参数时报 `INVALID_ARGS` 且 body 未执行。
- `test_huge_integer_arguments_are_invalid_args`（L89-L94）与 `test_huge_integer_output_is_invalid_tool_output`（L97-L102）：5000 位整数与 `10**400` 分别命中参数/输出错误。
- `test_body_exception_is_structured`（L145-L153）：`RuntimeError("boom")` 映射为 `TOOL_ERROR` 且 message 保留原文。
- `test_body_timeout_error_is_a_tool_error_not_harness_timeout`（L204-L214）：body 自抛 `TimeoutError` 仍记为 `TOOL_ERROR`。
- `test_caller_first_drain_preserves_late_body_error`（L217-L239）：先取消再读，晚到的真实失败仍报 `genuine late failure`。
- `test_caller_cancel_wins_over_later_timeout`（L315-L331）与 `test_genuine_tool_error_after_cancel_is_preserved`（L334-L351）：取消与工具自身错误分别胜出。
- `test_timeout_drains_cooperative_body_before_returning`（L417-L433）：返回后 `finished` 已置位且耗时低于 0.15 秒。
- `test_approval_outcomes_are_fail_closed`（L539-L568）：无审批器报 `APPROVAL_UNAVAILABLE`，`rejected/cancelled/unavailable` 映射到对应码。
- `test_presentation_fallback_when_presenter_raises`（L571-L583）：展示回调抛错降级为 `call_view`/`result_view` 均为 None，不判失败。
- `test_definition_requires_object_parameters_and_bounded_timeout`（L586-L606）：非 object 参数、`timeout_s=0`、超大超时都必须抛错。

## 依赖与契约
- 依赖 `bookfriend.harness.tools` 的错误码常量：`INVALID_ARGS`、`INVALID_TOOL_OUTPUT`、`TOOL_ERROR`、`TOOL_TIMEOUT`、`TOOL_ABORTED`、`TOOL_ABORTED_BEFORE_DISPATCH`、`TOOL_DENIED`、`UNKNOWN_TOOL`、`APPROVAL_*`。
- 依赖 `ToolPipeline.prepare/dispatch`、`ToolResult.to_message`、`GenericCallView`、`GenericResultView`、`PreToolDecision`、`ToolRuntimeError`。
- 使用 `v1_03_helpers.make_tool` 构造定义，并借 `CancelToken` 与 `threading.Timer` 触发取消。

## 风险与边界
- 多个用例使用真实 `time.sleep` 与 0.01/0.02/0.05/0.2 秒级超时（L221、L319、L371、L425），在高负载机器上存在抖动风险。
- `test_prepare_cancel_and_pre_execute_deny`（L436-L451）复用同一 `make_tool()` 实例到两个 pipeline，跨用例共享状态需保持无副作用。
- 未覆盖并行批执行 `execute_tool_batch` 的调度路径，该部分在 `v1_04` 用例中另行覆盖。
- 断言依赖错误 message 的精确文本（L153、L214、L239、L451），文案调整即失败。
