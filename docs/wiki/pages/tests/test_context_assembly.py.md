# tests/test_context_assembly.py
- sha256: 185d031312df38a5aede02fd45ca1a78b2d64120de5fef88b10ecfaafe750f0b
- category: test
- loc: 104
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 SystemPrompt 的 section/context/tool_order 注册与 assemble 渲染语义。
- 验证变量插值、未定义变量严格报错、complete 独占、retire 剔除与 dispose 注销。
- 验证 AgentLoop 采用装配结果并把 system/message 连同 source 元数据写入会话。

## 关键实现
- `_session`/`_tools`（L13-L21）：会话 id 为 assembly；工具以 b、a 逆序注册，用于检验排序。
- `test_sections_render_in_order_and_interpolate`（L24-L31）：order 控制顺序，`{{turn}}` 插值、`{{tools}}` 渲染为 "a,b"（按名排序），最终文本等于 "early a,b\n\nlate 3"。
- `test_undefined_variable_is_strict`（L34-L38）：未定义占位符抛 ValueError，匹配 "undefined prompt variable"。
- `test_complete_section_suppresses_others`（L41-L47）：complete=True 的 section 独占输出，且 assembly.complete 为 True。
- `test_retired_section_is_dropped`（L50-L55）与 `test_section_dispose_removes_registration`（L82-L88）：retire=True 与 dispose() 注册项都不参与渲染。
- `test_tool_order_validation_and_ordering`（L58-L67）：tool_order 使输出顺序为 ("a","b")；登记未知工具名后在 assemble 阶段抛 ValueError(match="unknown tools")。
- `test_contexts_evaluate_and_suppress_non_required`（L70-L79）：contexts 按 order 输出元组，suppress=True 时仅保留 required 项。
- `test_loop_uses_system_prompt_assembler_and_writes_admission`（L91-L104）：ScriptedAdapter 驱动 followup 后会话恰有一条 system/message，source.kind 为 "system-prompt"，sections[0].name 为 "base"。

## 依赖与契约
- 被测模块：bookfriend.harness.context.SystemPrompt/render_prompt、agent.AgentOptions、session.Session/SessionHeader、llm.ToolSchema。
- 复用 tests/v1_04_helpers.py 的 make_loop、text_script、user_text、ScriptedAdapter（L10 与 L93 局部导入）。
- 无磁盘与网络 fixture。

## 风险与边界
- 依赖 tests 目录内的裸模块导入路径，脱离 pytest rootdir 运行时导入失败。
- 断言依赖精确换行 "\n\n" 与英文错误消息原文。
- L104 期望 default_text 自动生成名为 "base" 的 section，属隐式契约，文件内未直接声明该登记行为。
