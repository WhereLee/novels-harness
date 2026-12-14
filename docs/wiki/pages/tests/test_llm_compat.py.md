# tests/test_llm_compat.py
- sha256: c819cd96e662d1235fdaafe245cd66dcb751ec870292c7943f805c4bb1ebf336
- category: test
- loc: 107
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 ChatClient 在 responses 协议下的消息归一化、工具 schema 传递与流式增量回调。
- 覆盖 primary 失败后回退到 chat_completions 协议并累计全局回退计数器。
- 覆盖空消息列表被直接拒绝的入参校验。

## 关键实现
- `make_client`（L12-L22）：provider 指向 http://127.0.0.1:9（丢弃端口），模型对象只含 model 字段。
- `response`（L25-L33）：构造 LLMResponse，固定 prompt=3、completion=2、finish_reason=stop。
- `test_chat_converts_messages_and_returns_primary`（L36-L82）：以实例属性替换私有 `_collect`；断言 client.protocol 为 "responses"；system/user/assistant(含 tool_calls)/tool 四类字典消息分别转成 UserMessage、AssistantMessage、ToolResultMessage（L78-L80）；options.tools[0].name 为 search_text；on_delta 依次收到 "o"、"k"。
- `test_chat_falls_back_to_chat_protocol`（L85-L101）：`_collect` 对 provider 非 "-chat" 抛 LlmError.create("primary down", "PROVIDER_ERROR")，回退后 content 为 fallback、protocol 为 "chat_completions"；llm_counters 的 protocol_fallback_attempts 与 protocol_fallback_success 相对 before 递增。
- `test_chat_rejects_empty_messages`（L104-L107）：空列表触发 LlmError。

## 依赖与契约
- 被测模块：bookfriend.harness.llm.compat 的 ChatClient/LLMResponse/llm_counters，errors.LlmError，types 的 AssistantMessage/ToolResultMessage/UserMessage。
- 用私有方法 `_collect` 打桩替代真实 HTTP，provider 的 base_url 选用保留丢弃端口避免误连。

## 风险与边界
- 白盒替身绑定 `_collect（options, on_delta, **kwargs）` 签名，内部重构即失效。
- 计数器为全局状态，只做前后增量比较，不校验具体数值。
- 未覆盖流式 SSE 解析、重试策略、工具参数非 JSON 等分支。
