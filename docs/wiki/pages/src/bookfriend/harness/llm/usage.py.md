# src/bookfriend/harness/llm/usage.py
- sha256: 3ec516d8b6ed6b8a7eba660b90c625bd892ded4472f4ce4d76690686dd273b3e
- category: code
- loc: 120
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 把不同 provider 协议的 usage 字段归一化为 TokenUsage。
- 覆盖 Responses 风格（input_tokens/output_tokens）与 Chat 风格（prompt_tokens/completion_tokens）两套字段。
- 对异常计数做严格校验并抛出 MALFORMED_RESPONSE。

## 关键实现
- `_detail`（L11-L13）：取 Mapping 型详情对象，否则空映射。
- `_count`（L16-L19）：拒绝 bool、非 int 与负数，违者抛 LlmError(MALFORMED_RESPONSE)；`_optional_count`（L22-L25）允许 None。
- `_normalized`（L28-L60）：cached 不得超过 prompt 总量；reasoning 不得超过 output；input_tokens 存为未缓存部分（prompt−cached）；total 缺省时为 prompt+cache_write+output；若给定 total 小于已知合计则置 None（视为不可信）。
- `normalize_responses_usage`（L63-L81）：读 input_tokens/output_tokens，cached 取 input_tokens_details.cached_tokens，reasoning 取 output_tokens_details.reasoning_tokens。
- `normalize_chat_usage`（L84-L117）：读 prompt_tokens/completion_tokens；cached 依次尝试 prompt_tokens_details、input_tokens_details 的 cached_tokens，再退回顶层 prompt_cache_hit_tokens、cached_tokens、cache_read_input_tokens；reasoning 先取 completion_tokens_details 再退回顶层 reasoning_tokens。

## 依赖与契约
- 依赖 `.errors`（MALFORMED_RESPONSE/LlmError）与 `.types.TokenUsage`。
- 输出契约：TokenUsage 的 input_tokens 是未缓存输入；cache_read_tokens 为缓存命中；total_tokens 可能为 None。
- 缺失字段按 0 处理，因此 provider 不返回 usage 明细时得到全零计量。

## 风险与边界
- 字段名大小写与变体有限，未列出的 provider 变体（如 cache_creation_input_tokens）不会被识别。
- total 小于已知合计时静默置 None 而非报错，可能掩盖 provider 侧异常。
- 未发现其他显式风险。
