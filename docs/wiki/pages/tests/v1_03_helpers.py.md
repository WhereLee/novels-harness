# tests/v1_03_helpers.py
- sha256: 9b8fbfb778ef4719bb4b9ab1eaf762b0a92e5dcd153a0ae085018e4d78ce8e3d
- category: test
- loc: 79
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 为 V1-03 工具系统测试提供统一的 ToolDefinition 工厂（非测试用例文件）。
- 以默认实现屏蔽现有工具契约的样板参数，让用例只关注被测行为。
- 提供与默认工具匹配的 ToolCallBlock 构造器。

## 关键实现
- `DEFAULT_PARAMETERS`（L15-L20）：单一必填字符串属性 text、additionalProperties=False 的 JSON Schema。
- `make_tool`（L23-L73）：execute 缺省时返回 {"text": str(args["text"])}；render 缺省时以 json.dumps(sort_keys=True) 渲染为单个 TextBlock；parameters/output_schema 缺省为 DEFAULT_PARAMETERS 与 {"type":"object"}；present_call 缺省为 GenericCallView("<name>: <text>")；present_result 缺省为 GenericResultView(title="<name> done")；最终组装 ToolDefinition（含 timeout_s、concurrency_safe 透传）。
- `call`（L76-L79）：构造 ToolCallBlock(call_id, name, '{"text": ...}')，默认 call-1/echo，与 make_tool 的入参 schema 对齐。

## 依赖与契约
- 依赖被测模块：bookfriend.harness.tools 的 GenericCallView/GenericResultView/ToolDefinition/ToolOutput/ToolResult，以及 bookfriend.harness.llm.types 的 TextBlock/ToolCallBlock。
- 调用方：test_harness_v1_03_registry.py、test_harness_v1_03_conformance.py、test_harness_v1_03_batch.py、test_harness_v1_03_pipeline.py、test_harness_v1_04_agent.py、test_harness_v1_04_nonfiction_smoke.py、test_harness_v1_04_review_fixes.py、test_harness_v1_06_presentation.py。
- 隐式契约：ToolDefinition 需要 parameters/output/execute 及可选 timeout_s/concurrency_safe/present_call/present_result。

## 风险与边界
- 默认 present_result 返回的标题 "<name> done" 被多个用例断言，改动即跨文件失败。
- 工厂默认值掩盖了真实工具对 render 输出格式的多样性，只覆盖通用路径。
- 非测试文件名不带 test_ 前缀，不被 pytest 收集，但对导入方是硬依赖。
