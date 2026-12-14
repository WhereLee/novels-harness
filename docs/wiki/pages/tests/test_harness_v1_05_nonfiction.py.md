# tests/test_harness_v1_05_nonfiction.py
- sha256: 8b9382947cf0c0402c018bac7fd1009cfac123804225db3e4d5be76b07662ed4
- category: test
- loc: 83
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖长会话触发压缩（BasicCompactionEngine + LlmSummarizer）后以 compact-checkpoint 继续对话。
- 验证压缩摘要调用被标记为 purpose="compaction" 且写入 compaction/summary 事件。
- 验证压缩后续轮次正常完成且工具调用与工具结果不产生孤儿配对。

## 关键实现
- `_summary_text`（L20-L25）：非虚构写作场景摘要（标题 Tide Tables、1932 港口小镇、灯塔看守人叙事），作为脚本化模型第二段输出。
- `test_long_session_compacts_and_continues_without_orphan_results`（L28-L83）：ScriptedAdapter 预置三段输出（draft one、摘要、continued after checkpoint）；LlmRuntime.register_adapter(["p"]) 后构造 LlmSummarizer 与 CompactSpec(context_window=200_000, threshold_ratio=0.9, retain_tokens=0, summary_max_tokens=512)，装配 BasicCompactionEngine 与 AgentLoop(compaction=engine)。
- 同用例 L60-L71：followup 一段带 "context " 重复 600 次的提示并 when_idle，再 compact_now()；断言返回非 None、derive_messages 末条 source.kind 为 "compact-checkpoint"、存在 compaction/summary 事件、adapter.calls[1].purpose 为 "compaction"。
- 同用例 L73-L83：继续 followup "Continue with the opening paragraph." 后最后一个 turn/end 的 reason.kind 为 "completed"；derive_messages 序列化文本包含 "continued after checkpoint"；工具调用与工具结果事件数量相等；最后 handle.dispose()。

## 依赖与契约
- 被测模块：bookfriend.harness.compaction 的 BasicCompactionEngine/CompactSpec/LlmSummarizer、agent.AgentLoop/AgentOptions、llm.LlmRuntime、meter.TokenMeter、context.SystemPrompt、tools.ToolRegistry。
- 复用 tests/v1_04_helpers.py 的 ScriptedAdapter/text_script/user_text 驱动脚本化模型，无真实网络。

## 风险与边界
- 三段脚本按调用顺序出栈，压缩流程一旦多调或少调一次模型即错位失败。
- 断言 adapter.calls[1].purpose、source.kind、reason.kind 等字符串常量，命名调整会打破。
- 未断言摘要正文内容质量，也未覆盖压缩失败或摘要超长被截断的分支。
