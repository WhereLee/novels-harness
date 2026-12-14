# tests/test_harness_v1_03_conformance.py
- sha256: baad03563bf9194c42ffbc49a33eebbc31e86e9eb6d4c364f2dad640979df883
- category: test
- loc: 47
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 验证工具注册表向模型投影的 schema 不含宿主字段（execute）。
- 验证新增工具无需改动 ToolPipeline 与 execute_tool_batch 的批量执行代码。
- 验证工具结果可转为模型历史中的 tool 角色消息。

## 关键实现
- `test_registry_projects_model_schemas_without_host_fields`（L13-L20）：注册 alpha/beta 后 model_schemas 名称顺序保持注册顺序，均为 ToolSchema 实例且都无 execute 属性。
- `test_new_tool_needs_no_pipeline_or_batch_change`（L23-L35）：先只注册 first，执行单调用批次结果非错误；再注册 second 后单批次并行执行两个调用，结果顺序为 ["first","second"] 且均无 is_error。
- `test_tool_results_enter_model_history`（L38-L47）：批执行一条 call("ok") 后 to_message() 返回 ToolResultMessage，tool_call_id 为 call-1、is_error 为 False，to_record()["role"] 为 "tool"。

## 依赖与契约
- 被测模块：bookfriend.harness.tools 的 ToolPipeline/ToolRegistry/execute_tool_batch，bookfriend.harness.llm 的 ToolResultMessage/ToolSchema。
- 工具定义来自 tests/v1_03_helpers.py 的 make_tool 与 call（默认 name=echo、call-1、参数 {"text": ...}）。
- 契约：批次结果按输入调用顺序返回；to_message 产出与模型协议对齐的 tool 消息。

## 风险与边界
- 断言"新工具零改动"是结构性承诺，一旦 pipeline 需要登记元数据，本用例会与实现冲突。
- 只执行 echo 类成功路径，未覆盖工具抛错、超时或并发不安全的调度。
- 断言依赖 ToolSchema 具体类型而非结构，类型包装调整即失败。
