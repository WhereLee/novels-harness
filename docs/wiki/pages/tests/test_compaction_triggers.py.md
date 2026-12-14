# tests/test_compaction_triggers.py
- sha256: f8cb72c1345b067da8593d15cc9b8c73e5a2873511a1c6d7686c1a2054139aa2
- category: test
- loc: 241
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 AgentLoop 中压缩触发时机：步前压力压缩后继续、模型切换时 fail-closed 压缩。
- 验证上下文溢出错误仅在 generation 前进后重试，否则保留原错误。
- 验证 surface 替换后 request/header 的 series 原因、runtime-context 只写一次、压缩重试后 system 重建。
- 验证两次溢出后再次重建仍可完成，且 TokenMeter 测量节点与 surface_nodes 一致。

## 关键实现
- `_session`（L23-L24）/`_summary`（L27-L32）/`_engine`（L35-L42）：构造会话、固定摘要输出与 BasicCompactionEngine。
- `_SwitchEngine`（L45-L57）：记录 compact_if_needed 的 kwargs，require_below_threshold 时抛 MODEL_SWITCH_COMPACTION_FAILED。
- `test_pre_step_pressure_compacts_then_continues`（L60-L78）：context_window=300/threshold 0.5 下大消息触发 compaction/summary，turn 仍 completed，assistant 消息 2 条。
- `test_model_switch_pressure_is_fail_closed`（L81-L98）：切到 q/m2 时以旧 header(provider p) 调用压缩且 require_below_threshold=True，失败导致 turn/end error。
- `test_overflow_error_retries_only_after_generation_advance`（L101-L123）：先 CONTEXT_WINDOW_EXCEEDED 再成功，适配器被调 2 次，出现 compaction/summary，回合 completed。
- `test_overflow_without_generation_advance_keeps_original_error`（L126-L145）：空操作引擎不推进 generation，错误信息 "too big" 原样保留。
- `test_series_header_after_surface_replacement`（L148-L165）：surface_op replace 改写首条用户消息后，request/header 的 reason 依次为 initial、series。
- `test_runtime_context_written_once_when_unchanged`（L168-L187）：两轮对话只写一条 source.kind=runtime-context 的 user/message，sections 名为 time-context。
- `test_system_rebuild_after_compaction_retry`（L190-L210）：两次 system/message，最后一条 source.reset 为 True。
- `test_overflow_retries_again_after_a_rebuild`（L213-L241）：连续溢出触发 2 次 compaction/summary 并完成；measurement.nodes 的 seq 序列等于 session.surface_nodes。

## 依赖与契约
- 依赖 `v1_04_helpers`（ScriptedAdapter、error_script、make_loop、text_script、user_text）与 bookfriend.harness.compaction（BasicCompactionEngine、CompactSpec、CompactionError、SummaryOutput）。
- 依赖 bookfriend.harness.context.SystemPrompt、harness.meter.TokenMeter、session.Session/SessionHeader/SurfaceOp。
- 契约：错误码 CONTEXT_WINDOW_EXCEEDED 触发重试；CompactionError code=MODEL_SWITCH_COMPACTION_FAILED 表示切换失败。

## 风险与边界
- 断言基于 scripted 适配器调用次数与事件顺序，AgentLoop 重试策略调整会连锁破坏多个用例。
- context_window 取值（300、1_000_000）与 retain_tokens=0 是魔法数字，阈值逻辑改变会改变触发点。
- 未断言压缩摘要的具体内容或质量，仅验证控制流与事件存在性。
