# tests/test_harness_v1_02a_usage.py
- sha256: 3adb3439250b0944afa643f7537f01250887884d23ae02644e0bc27ae5dc8d41
- category: test
- loc: 106
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 TokenUsage 归一化的两个入口：normalize_responses_usage 与 normalize_chat_usage。
- 验证 cached/reasoning 子计数从主计数扣减、缺失 total 的合成、不一致 total 的丢弃。
- 验证非法计数与非法 usage 类型统一抛 LlmError。

## 关键实现
- `test_responses_usage_subtracts_cached_tokens`（L13-L29）：input 100、cached 40 归一为 input_tokens=60、cache_read_tokens=40、reasoning_tokens=5，total 保留原始 120，并与 TokenUsage 实例整体相等比较。
- `test_chat_usage_reads_alternate_cache_fields`（L32-L44）：prompt 50、prompt_cache_hit_tokens 30 得 input_tokens=20、cache_read_tokens=30；completion_tokens_details.reasoning_tokens=4。
- `test_missing_total_is_synthesized`（L47-L55）：缺 total_tokens 时按 input+output（10+5）合成 15。
- `test_chat_cache_creation_is_not_double_counted`（L58-L68）：cache_creation_input_tokens=4 不扣减 prompt_tokens（input 保持 10），cache_write_tokens 为 None，total 合成 15。
- `test_inconsistent_total_is_omitted`（L71-L79）：total 1 小于 10+5 时置 None。
- 三例异常路径（L82-L106）：cached(2)>input(1)、reasoning(2)>completion(1)、usage 传 list，均抛 LlmError。

## 依赖与契约
- 被测模块：bookfriend.harness.llm.usage 的 normalize_chat_usage、normalize_responses_usage；返回 bookfriend.harness.llm.types.TokenUsage。
- 纯函数级测试，不依赖 fixture、网络或磁盘。

## 风险与边界
- 断言直接对 TokenUsage 数据类做实例相等，字段增删即整例失败。
- 未覆盖负数 token、字符串数字、缺 input/output 字段等异常输入。
- 合成与丢弃规则属隐式契约，本文件只验证结果，未见规则出处说明。
