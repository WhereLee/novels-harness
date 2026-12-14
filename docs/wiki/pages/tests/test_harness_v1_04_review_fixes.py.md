# tests/test_harness_v1_04_review_fixes.py
- sha256: cbe781a8ed6047bc45ca7960bb23067c7ad491cd298ec5e5a63e69f2d41e4bd8
- category: test
- loc: 579
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 AgentLoop 取消时的工具批收口：并行与屏障调用各留一条结果（L71-L121）。
- 验证 Session 追加的跨线程串行化与 seq 连续性（L124-L152）。
- 覆盖 steer 消息在运行轮中不丢、不重复（L155-L198）。
- 覆盖检查点写入失败在 step/request/tool 三处阻断后续动作（L244-L303）。

## 关键实现
- `_FlakySink`（L37-L52）按第 N 次 `flush` 抛 `RuntimeError("disk full")`，用于注入持久化故障。
- `_multi_tool_script`（L55-L68）把多条 tool-call 拼成一个 `FinishChunk(ToolCalls())`。
- `test_cancel_with_prefetched_barrier_keeps_one_call_per_id`（L71-L121）：`c1` 得 `TOOL_ABORTED`、`c2` 得 `TOOL_ABORTED_BEFORE_DISPATCH`，且每条结果 `source_event_seqs` 指向对应调用。
- `test_session_appends_are_serialized_across_threads`（L124-L152）：4 线程各 200 条后 `seq==800`，seq 列表为 0..799，id 全不重复。
- `test_concurrent_steer_messages_survive_the_running_turn`（L155-L198）：40 条 steer 全部落地且各出现一次，末事件为 completed。
- `test_replay_state_is_persisted_and_rehydrated`（L201-L241）：`assistant.data["message"]["source"]["replayState"]` 与下一请求的 `source.replay_state` 同为 `envelope.to_record()`。
- `test_pre_step_checkpoint_failure_blocks_the_model_call`（L244-L259）：事件序列恰为 `agent/inbox/spliced`、`turn/start`、`turn/end`，adapter 未被调用。
- `test_request_checkpoint_failure_blocks_adapter_dispatch`（L262-L275）：存在 `request/header`、无 `assistant/message`，轮末 reason 为 error。
- `test_tool_checkpoint_failure_skips_the_body`（L278-L303）：工具体未执行，产出 1 条 `TOOL_ERROR` 结果，轮仍正常 completed。
- `test_inbox_rejects_duplicate_ids_across_queues`（L306-L327）：跨队列重复 id 抛 `ValueError("already pending")`；从事件还原 inbox 时同样拒绝。
- `test_recovery_append_survives_an_intervening_write`（L465-L531）：恢复写入期间插入 `user/message` 噪声，结果仍 1 条、码为 `TOOL_OUTCOME_UNKNOWN`，seq 连续。
- `test_double_recovery_failure_keeps_step_error_primary`（L534-L579）：抛 `AgentStepRecoveryError`，`__cause__` 为原始的 `step result down`。

## 依赖与契约
- 依赖 `bookfriend.harness.agent`（`AgentCancelCause`、`AgentInbox`、`AgentOptions`、`new_user_message`、`AgentStepRecoveryError`）。
- 依赖 `bookfriend.harness.llm` 的 `ReplayEnvelope`、`BlockStart`、`ToolCallDelta`、`FinishChunk`、`ToolCalls`、`Stop`、`TextDelta`。
- 依赖 `v1_03_helpers.make_tool`（含 `concurrency_safe`）与 `v1_04_helpers`（`ScriptedAdapter`、`make_loop`、`make_session`、`text_script`、`tool_script`、`user_text`）。
- 通过 `Session(..., sink=...)` 注入自定义 sink，实现事件写入故障注入。

## 风险与边界
- 依赖私有模块变量 `bookfriend.harness.agent.loop.ToolCallRecovery` 的 monkeypatch（L466-L513），路径或名称变更即失败。
- `test_recovery_append_survives_an_intervening_write` 在恢复过程中主动插写事件（L497-L504），对实现时序敏感。
- 线程用例以 `join(5.0)`、`barrier.wait(2.0)` 兜底（L129、L146-L148），慢机器存在抖动。
- 未覆盖 sink 在 flush 成功后崩溃、或进程崩溃后从半写日志恢复的重放场景。
