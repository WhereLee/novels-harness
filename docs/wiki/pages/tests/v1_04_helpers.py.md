# tests/v1_04_helpers.py
- sha256: c02f29b9d76d910ef7285e4d17fe6e77dd28410daf33d7892ae034bcf21acb56
- category: test
- loc: 140
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 为代理循环测试提供脚本化 LLM 适配器与常用脚本构造器。
- 提供 text/tool/error 三类固定 chunk 序列，便于断言事件流。
- 提供会话、AgentLoop、用户消息构造与线程等待小工具。

## 关键实现
- `ScriptedAdapter`（L28-L66）：按队列逐个弹出脚本；先追加 calls 记录，再取脚本，可为异常（直接 raise）或可调用生成器（yield from）；队列为空抛 AssertionError；可选 RetryPolicy。
- `provider_info`（L41-L43）/`resolve_model`（L47-L55）：Scripted 提供者；context_window=128000、default_max_tokens=1024。
- `text_script`（L69-L79）：BlockStart(text) + TextDelta + UsageChunk（默认 1/1 或指定）+ FinishChunk(Stop())。
- `tool_script`（L82-L96）：BlockStart(tool-call) + ToolCallDelta（id/name/arguments）+ FinishChunk(ToolCalls())。
- `error_script`（L99-L100）：单个 FinishChunk(Error(LlmFailure(message, code)))，默认 code=SERVER。
- `make_session`（L103-L104）：固定 id 与 created_at=0 的会话。
- `make_loop`（L107-L119）：在 LlmRuntime 注册 provider "p" 的适配器，构造 AgentLoop（可传 registry 与额外 kwargs）。
- `user_text`（L122-L123）：经 new_user_message 生成用户消息 dict。
- `scheduled`（L126-L140）：在线程中执行回调并 join 指定超时，返回是否完成。

## 依赖与契约
- 依赖 bookfriend.harness.agent（AgentLoop、new_user_message）、harness.llm（LlmAdapter、LlmRuntime、各种 chunk 类型）、harness.session、harness.tools.ToolRegistry。
- 契约：所有脚本 provider 固定为 "p"；text_script 的 UsageChunk 默认 input=1/output=1，影响 meter 断言。
- 被 test_compaction_triggers、test_harness_v1_08a_* 等通过 text_script/tool_script/error_script/make_loop 复用。

## 风险与边界
- 脚本队列耗尽以 AssertionError("no scripted attempt left") 表示，编排失误表现为断言噪声。
- 固定 provider "p" 使 make_loop 无法直接测试多 provider 路由。
- scheduled 线程异常会被吞掉（只返回布尔），失败原因不可见。
