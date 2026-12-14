# tests/test_meter.py
- sha256: f307b5334baa4077ab837ea2ebdf58d9e395eadea79fc68cb27b3cb57e0e2860
- category: test
- loc: 121
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 token 估算原语：estimate_text 按码点向上取整、estimate_message 固定开销、estimate_tools 非零。
- 验证测量使用 usage 锚点加签名增量（surface_delta），新增表面内容使总量上升。
- 验证 header 变化丢弃锚点（baseline=surface_tokens、delta=0）。
- 验证压缩后 fold_surface 的表面 token 下降。

## 关键实现
- `_session`（L15-L16）：空会话构造。
- `test_estimate_text_rounds_up_code_points`（L19-L23）：空串 0、1 字符 1、4 字符 1、5 字符 2。
- `test_estimate_message_and_tools`（L26-L31）：用户文本消息估算为 4+4+1；含描述的工具 schema 估算大于 0；空 system content 为 0。
- `test_measure_uses_usage_anchor_and_signed_delta`（L34-L68）：带 totalTokens=510 的 assistant 消息使 baseline=510 且 total=baseline+surface_delta；再追加 800 字符消息后 delta 与 total 均增大。
- `test_anchor_is_dropped_when_header_changes`（L71-L94）：传入不同 provider 的 header 时 delta=0 且 baseline=surface_tokens。
- `test_compaction_shadow_price_lowers_surface_tokens`（L97-L121）：三条 400 字符消息压缩为 "tiny" 摘要后 fold_surface 的 surface_tokens 小于压缩前；compact_now 返回非空。

## 依赖与契约
- 依赖 bookfriend.harness.meter（TokenMeter、estimate_message、estimate_text、estimate_tools、fold_surface）与 harness.compaction（BasicCompactionEngine、CompactSpec、SummaryOutput）、harness.llm.ToolSchema、harness.session.Session/SessionHeader。
- 契约：measure(session, header) 返回含 baseline/surface_tokens/surface_delta/total 的测量对象；request/header 事件参与锚点选择；assistant/message 的 usage 使用 record 键 inputTokens/outputTokens/totalTokens。
- 纯内存测试。

## 风险与边界
- 断言估算公式的精确值（4+4+1、5 字符 2 token），估算策略调整会破坏。
- 锚点匹配依赖 header 的 provider/model 相等判定；相同 provider 不同 model 未覆盖。
- 未覆盖 cache token 参与估算或流式部分 usage 的边界。
