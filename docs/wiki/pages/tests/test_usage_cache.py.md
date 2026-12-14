# tests/test_usage_cache.py
- sha256: cd08bf961baee5cbe68ee114130cc376cb7ffe722ebf2aaccc356ed8dd337dec
- category: test
- loc: 35
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 bookfriend.usage.Usage 对多次 LLMResponse 的 token 累计。
- 验证 cached_tokens 汇总与 cache_miss_tokens 派生计算。

## 关键实现
- `test_usage_accumulates_cached_tokens_and_miss`（L7-L35）：先 add 一条 prompt=1000、completion=10、cached=768 的 LLMResponse，再 add 一条 prompt=500、completion=5、cached=0 的响应。
- 断言 as_dict() 的 prompt_tokens 为 1500（两次相加）、cached_tokens 为 768（累计）、cache_miss_tokens 为 732（1500 减去 768），L32-L35。
- LLMResponse 其余字段以空 content、空 tool_calls/annotations、finish_reason="stop" 构造，说明 Usage 只消费 token 相关字段。

## 依赖与契约
- 被测模块：bookfriend.usage.Usage（add、as_dict）。
- 输入类型：bookfriend.harness.llm.compat.LLMResponse（需提供 prompt_tokens/completion_tokens/cached_tokens）。
- 输出契约：as_dict 至少包含 prompt_tokens、cached_tokens、cache_miss_tokens 三个键。

## 风险与边界
- 只校验 prompt 侧口径，未断言 completion_tokens 与总调用次数。
- cache_miss 由 prompt 减 cached 推导，若实现改为累加各次 miss，两式在部分缓存场景下会分歧，本用例未区分。
- 用例名含 reasoning 字样但实际未构造 reasoning_tokens，语义覆盖有限。
