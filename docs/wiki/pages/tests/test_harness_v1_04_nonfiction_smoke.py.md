# tests/test_harness_v1_04_nonfiction_smoke.py
- sha256: da191b581a40c871a850b6489b152c74082723d3dfd429b08d214188a1ba5afe
- category: test
- loc: 113
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 以非虚构语料 fixture 跑多步问答冒烟：lookup → read_note → 文本作答。
- 验证三步 step/start、两次 tool/call 与 tool/result 的事件计数。
- 验证回合以 completed 结束且最终回答包含目标实体名。

## 关键实现
- `_corpus`（L13-L15）：从 tests/fixtures/nonfiction_smoke.json 读取含 paragraphs 的语料。
- `_registry`（L18-L78）：注册两个工具——lookup 按 term 在段落文本中做小写包含匹配并返回 matches；read_note 按 id 返回段落或空文本；两者均通过 `make_tool` 声明 parameters 与 output_schema，additionalProperties 为 False。
- `test_nonfiction_smoke_multi_step_question`（L81-L113）：ScriptedAdapter 依次给 lookup(engine)、read_note(p2) 与最终文本；断言 step/start 恰好 3 次、tool/call 与 tool/result 各 2 次、最后一个事件 reason 为 {"kind": "completed"}、末条 assistant/message 文本含 "Ada Lovelace"。

## 依赖与契约
- 依赖 `v1_03_helpers.make_tool` 与 `v1_04_helpers`（ScriptedAdapter、make_loop、make_session、text_script、tool_script）。
- 依赖 bookfriend.harness.agent（AgentOptions、new_user_message）与 harness.tools.ToolRegistry。
- fixture 契约：tests/fixtures/nonfiction_smoke.json 含 paragraphs 列表，元素需有 id 与 text 字段。
- 无网络与真实模型，全部由脚本化适配器驱动。

## 风险与边界
- 断言依赖 fixture 语料中存在 "engine" 命中与 p2 段落，fixture 内容变化会改变工具结果。
- 最终文本由脚本固定，未验证模型组织答案的质量，仅验证管线连通。
- 未覆盖工具报错、并行工具调用或输出 schema 校验失败的路径。
