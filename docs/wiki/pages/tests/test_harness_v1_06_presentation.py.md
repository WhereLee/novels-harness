# tests/test_harness_v1_06_presentation.py
- sha256: 81b791d37e55d32ab8bffa7c826a68380cdfe6ff808c8016fc1cea7eed046719
- category: test
- loc: 55
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖工具调用/结果视图在会话事件中的持久化形态。
- 验证这些视图能穿过 HarnessSessionService 的 transcript 投影到达 API 快照。
- 验证投影 JSON 中视图的 content 字段以列表形式序列化。

## 关键实现
- `test_tool_views_are_durable_and_reach_the_projection_api`（L18-L55）：用 ScriptedAdapter 依次脚本化 tool_script("c1","echo",'{"text":"x"}') 与 text_script("done")，make_loop(adapter, registry=registry).create(...) 后 followup + when_idle。
- 同用例 L35-L40：会话中恰有一条 tool/result 事件，其 data.callView.card 为 "generic"、title 为 "echo: x"，resultView.title 为 "echo done"（与 v1_03_helpers 默认视图一致）。
- 同用例 L42-L55：注册会话到 HarnessSessionService 后取 snapshot 的 transcript 投影，断言 stateVersion 为 2；筛出 type=="tool/result" 的条目，其 callView/resultView 与事件 data 完全相等，且序列化后的 callView.content、resultView.content 为 list。

## 依赖与契约
- 被测模块：bookfriend.harness.agent.AgentOptions、bookfriend.harness.api.HarnessSessionService、bookfriend.harness.tools.ToolRegistry。
- 复用 tests/v1_03_helpers.make_tool 与 tests/v1_04_helpers 的 ScriptedAdapter/make_loop/make_session/text_script/tool_script/user_text。
- 事件与投影契约：tool/result 事件 data 携带 callView、resultView；transcript 投影条目保留同名字段并转成 JSON 友好结构。

## 风险与边界
- 断言 callView.title "echo: x" 与 resultView.title "echo done" 来自 helper 默认实现，helper 一改即跨文件失败。
- 依赖 transcript 投影 stateVersion 固定为 2。
- 只覆盖成功工具结果，未覆盖错误结果的视图与大型输出的截断展示。
