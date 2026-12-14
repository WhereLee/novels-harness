# scripts/v1_04_smoke.py

- sha256: fedbe348e9e766594b7cea9013e3abcea3a09a421b66a7226e6e77212ee5a41e
- category: code
- loc: 191
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

S9 接线证明之一：不接真实模型，用脚本化 `LlmAdapter` 驱动公开 `AgentLoop`，跑一次"两次工具调用 + 最终文本"的非虚构检索问答，把可机器读的摘要打到 stdout；末事件结束原因为 `{"kind": "completed"}` 时退出 0（L184-L187）。运行 `python scripts/v1_04_smoke.py`，无参数、无环境变量，结果不落盘。

## 关键实现

- `CORPUS`（L33-L46）：3 条关于 Analytical Engine 的笔记；`lookup`（L89-L97）按 `term` 子串匹配返回匹配列表，`read_note`（L99-L103）按 id 取文，未命中返回同 id 的空文本对象。
- `tool()`（L71-L83）：把 name/description/parameters/execute 包成 `ToolDefinition`，输出 schema 为 `{"type":"object"}`，render 用 `TextBlock(json.dumps(value))` 渲染。
- 工具注册（L105-L128）：`lookup` 与 `read_note` 均 `additionalProperties: False`，参数分别要求 `term`、`id`。
- 脚本编排（L130-L156）：`call_script` 产出 `BlockStart(tool-call)` + `ToolCallDelta(id,name,arguments_delta)` + `FinishChunk(ToolCalls())`；`text_script` 产出 `BlockStart(text)` + `TextDelta` + `UsageChunk(TokenUsage(10,5))` + `FinishChunk(Stop())`；`ScriptedAdapter`（L49-L68）每次 `stream` 计数并 `pop(0)` 下一条脚本，`resolve_model` 给 128k 上下窗。
- 主流程（L157-L169）：`LlmRuntime().register_adapter(["scripted"], adapter)`；会话 id `v1-04-wiring`；`AgentLoop(llm=runtime, tool_registry=registry).create(session, AgentOptions("scripted","demo"))` 后 `followup(new_user_message(...))`，用 `when_idle()` 同步等待完成。
- 摘要与判定（L170-L187）：统计事件类型列表、`step/start`、`tool/call`、`tool/result` 计数、末条 `assistant/message` 首个文本块，`turn_end` 取 `session.events[-1].data["reason"]`；verdict 为 pass 当且仅当 reason 等于 `{"kind":"completed"}`；打印 JSON 并以 0/1 退出。

## 依赖与契约

依赖 `bookfriend.harness` 的 agent/llm/session/tools 子包可导入；脚本未插入 sys.path，因此要求已安装包（如 `pip install -e .`）或 `PYTHONPATH=src`。无网络、无文件读写、无 git 依赖；唯一输出是 stdout 上的 JSON 摘要，供人工或外层工具转存。

## 风险与边界

- `ScriptedAdapter.stream` 用 `pop(0)`，agent 调用次数超过三条脚本时抛 `IndexError`，不会给出可读失败结论。
- 摘要取 `session.events[-1]` 与最后一个 `assistant/message`（L171-L173），事件流为空或缺该类型时同样抛异常，脚本无 try/except。
- 判定只看 turn 结束原因，不校验工具结果内容、检索命中或引用，属接线级证明而非质量门禁。
- 结果不含 provenance 且不落盘，无法作为可追溯证据文件复用。
