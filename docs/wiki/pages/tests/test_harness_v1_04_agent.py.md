# tests/test_harness_v1_04_agent.py
- sha256: 928aa7e694013ac837757ad6fed55e206b09facf957da0a0e5d7c4a101f66cd2
- category: test
- loc: 522
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 harness AgentLoop 的单轮生命周期：turn/step 事件序、消息派生、空闲状态回落。
- 覆盖工具调用与结果配对、additional_contexts 与 steer 在下一边界的注入。
- 覆盖取消、预算、max-tokens、审批审计、重试事件顺序等运行时机制。
- 覆盖 AgentInbox 的认领/归还/中断恢复与 resume 恢复语义。

## 关键实现
- `test_turn_completes_without_tools_and_writes_bounded_events`（L41-L58）：turn/start 先于 step/start，末事件 turn/end 的 reason 为 completed，derive_messages 得到 user+assistant 两条。
- `test_tool_call_pair_and_additional_context_join_next_step`（L60-L96）：tool/result.source_event_seqs 指向 tool/call.seq，post_execute 附加上下文作为新 user/message 进入下一步，step/start 计 2 次。
- `test_steer_is_consumed_at_the_next_step_boundary`（L98-L130）：工具体内调用 agent.steer，user 文本序列为 ["hi","steer"]。
- `test_stream_progress_is_throttled_and_precedes_settlement`（L132-L158）：每个 TextDelta 之间 sleep 0.18s，assistant/stream 增量拼接为"一二三"且出现在 assistant/message 之前。
- `test_cancel_mid_stream_settles_interrupted_prefix_and_aborted_turn`（L160-L186）：流中取消后落一条 interrupted=True 的 assistant/message，turn/end reason 为 aborted+user。
- `test_retry_is_durable_before_and_after_the_wait`（L188-L212）：RetryPolicy(max_retries=1, 1ms) 下 llm/retry 事件先于 llm/retry-started，且存在 assistant/attempt 与 assistant/message。
- `_Approval`（L214-L222）与 `test_approval_audit_pair_is_turn_enclosed_and_fail_closed`（L224-L254）：asked/decided 成对且 id 一致，outcome 映射为 allowed-once。
- `test_token_budget_aborts_with_named_hook_reason`（L257-L275）与 `test_time_budget_aborts_named_reason`（L451-L470）：分别断言 reason 为 hook/turn-token-budget 与 hook/turn-time-budget。
- `test_max_tokens_is_sticky_at_turn_end`（L277-L296）：FinishChunk(MaxTokens) 使 turn 结束 reason 为 max-tokens。
- `test_inbox_claim_returns_and_interrupted_restore`（L298-L325）：claim 按 next-step/next-turn 顺序取消息，return_claims 归还，interrupted turn 后 restore_interrupted 回填 next_turn。
- `test_no_step_hard_limit`（L327-L345）：13 次工具调用 + 1 次文本共 14 个 step，无步数上限。
- `test_unknown_tool_still_pairs_call_and_error_result`（L347-L366）：未知工具仍配对结果，error.code=UNKNOWN_TOOL 且 isError=True。
- `test_cancel_during_tool_body_pairs_aborted_result`（L368-L395）：工具体阻塞被取消后结果为 TOOL_ABORTED。
- `test_maintenance_latches_wake_until_maintenance_ends`（L397-L419）：维护任务占用期间 followup 不触发模型调用，释放后才有 1 次调用。
- `test_resume_restores_interrupted_claim_into_next_turn`（L421-L449）：resume 后首个调用含 crash 消息，总 turn/start 为 3。
- `test_dispatch_identity_recheck_after_source_replacement`（L472-L489）：prepare 后源注册表替换工具，dispatch 返回 UNKNOWN_TOOL。
- `test_approval_audit_failure_is_fail_closed`（L491-L523）：audit.asked 抛错时不执行工具并返回 APPROVAL_UNAVAILABLE。

## 依赖与契约
- 被测模块：bookfriend.harness.agent（AgentCancelCause/AgentInbox/AgentOptions/new_user_message）、harness.llm（FinishChunk/MaxTokens/TextDelta/TokenUsage/ToolCallBlock/RetryPolicy）、harness.tools（ApprovalRequest/PostToolDecision/PreToolDecision/ToolRegistry/ToolPipeline/ToolResult/APPROVAL_UNAVAILABLE）。
- 复用测试辅助模块 v1_03_helpers.make_tool 与 v1_04_helpers（ScriptedAdapter/error_script/make_loop/make_session/text_script/tool_script/user_text）。

## 风险与边界
- 依赖真实时间：多处 sleep(0.18) 与 wait(2.0) 组合，CI 负载高时可能抖动。
- 未覆盖 route_plan 降级与多 provider 场景（由 fallback 专项文件负责）；本文件仅断言事件序列。
- 事件顺序断言依赖 types.index，若同一 turn 出现更多 step 会使计数断言（如 14）失效。
