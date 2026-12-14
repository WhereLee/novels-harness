# tests/test_harness_v1_02b_live.py
- sha256: 84e74b90b0df921847bdf22ac72dc0550af8d67100fc03d46eed698b184e912c
- category: test
- loc: 232
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 对真实 Anthropic Messages 兼容供应商做冒烟测试：文本、思考块、usage 统计。
- 验证工具调用流（echo）与 replay_state 二次请求（工具结果回填后收尾）。
- 通过环境变量控制是否启用（默认整文件跳过）与按 key 缺失逐例跳过。

## 关键实现
- `pytestmark`（L30-L33）：RUN_LIVE_LLM 不等于 "1" 时整个模块 skip，理由注明需 opt-in。
- `ROUTES`（L35-L52）：两套路由配置——deepseek-messages/deepseek-flash（base 环境 DEEPSEEK_MESSAGES_BASE_URL，默认 api.deepseek.com/anthropic，key DEEPSEEK_API_KEY，支持 effort）与 mimo-messages/mimo-v2.6-flash（MIMO_MESSAGES_BASE_URL、MIMO_API_KEY，不支持 effort）。
- `EFFORTS`（L54-L56）：off/low/high/max 四个 ReasoningEffort。
- `_load_env`（L59-L62）：调用 novel_harness.config.load_env。
- `_adapter`（L65-L92）：按环境变量取 key 与 base url，缺失 key 时 pytest.skip；构造 max_output_tokens=256 的 AnthropicMessagesAdapter。
- `_options`（L95-L112）：max_tokens=128、reasoning_effort="high"、temperature=0.0，可注入工具与消息序列。
- `_run`（L115-L123）：逐个 chunk 推入 BlockAssembler，遇 FinishChunk 即停止并返回。
- `test_live_messages_text_thinking_and_usage`（L134-L160）：finish 为 Stop()，至少含一个 ReasoningBlock，文本含 ok，usage 的 input/output 大于 0 且 total 不小于两者之和。
- `test_live_messages_tool_call_and_replay`（L167-L232）：第一轮 reason 为 ToolCalls()、存在 replay_state 与 ReasoningBlock，echo 参数为 dict 且 text 为字符串；第二轮把 assistant（带 replay_state 记录）与 ToolResultMessage 回填，最终 Stop() 且有非空文本。

## 依赖与契约
- 依赖 bookfriend.harness.llm.adapters.AnthropicMessagesAdapter/AnthropicMessagesConfig、llm.config.LlmModelConfig、llm.types.ReasoningEffort。
- 环境契约：RUN_LIVE_LLM=1 开关；DEEPSEEK_API_KEY/DEEPSEEK_MESSAGES_BASE_URL、MIMO_API_KEY/MIMO_MESSAGES_BASE_URL；密钥从不落盘。
- 真实网络请求发往供应商 API，无本地端口。

## 风险与边界
- 默认跳过，CI 常规运行不覆盖；启用后依赖外部网络与账号配额，结果受模型输出随机性影响。
- 文本断言 "ok" 与 echo 参数为字符串依赖模型遵循指令，属于易碎断言。
- 断言 ReasoningBlock 存在，若某供应商关闭思考输出（effort 不支持时）可能失败。
