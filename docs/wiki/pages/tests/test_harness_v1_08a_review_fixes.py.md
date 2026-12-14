# tests/test_harness_v1_08a_review_fixes.py
- sha256: ab0bfe01cd4800a07565007e4a3ee7457407abd051f9264979194f14a5dbb8b7
- category: test
- loc: 421
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖子代理运行时评审修复项：结算输出取最终文本而非工具调用、steer 跨结算保留、空白名单恢复。
- 覆盖结算通知（subagent-settled）内容与 reason，dispatch 结果折叠、descriptor 严格折叠。
- 覆盖 interrupt 结算后为空操作、settling 超时返回可重试错误等边界。

## 关键实现
- `_user`/`_echo_tool`（L23-L46）：构造 user 消息字典与带 output.render 的 echo_text 工具定义。
- `test_tool_using_child_reports_final_text_not_tool_call`（L49-L85）：result.output 与 subagent/end.lastAssistantMessage 均为 "FINAL ANSWER"，父会话收到含该文本的 subagent-settled 通知。
- `test_steer_admitted_while_running_survives_settlement`（L88-L137）：运行中 send_message 的文本在第二尝试被消费，turn/end 只有一条 completed，通知 source.stopReason=completed。
- `test_dispose_idle_completed_child_stays_completed`（L140-L162）：以 runtime._watch 空实现冻结自然结算后 dispose，stop_reason 仍为 completed。
- `test_restored_tool_filter_keeps_empty_allow_list`（L165-L197）：tool_filter=() 在首 epoch 与恢复 epoch 的 options.tools 均为 None 或 ()。
- `test_tool_call_outcome_uses_last_matching_result`（L200-L224）：`_tool_call_outcome` 取同 callId 的最后一条结果决定 error/success，无匹配返回 None。
- `test_interrupt_after_settlement_is_a_no_op`（L227-L241）：结算后 interrupt（user/ancestor 两种 kind）不抛错。
- `test_send_to_sibling_clears_closing_text_omission`（L253-L302）：子代理用 send_message 给 lead 与同级发信后，父通知仍保留 FINAL ANSWER A。
- `test_claimed_input_after_send_keeps_closing_text`（L305-L351）：send_message 后收到 follow-up 关闭文本继续保留为 REPLY ANSWER。
- `test_unknown_agent_name_is_typed_error`（L354-L359）：send_message 对未知名字抛 SubagentError(AGENT_NAME_NOT_FOUND)。
- `_fake_session`/`test_descriptor_fold_is_strict`（L362-L391）：version=2 或含多余字段的 descriptor 判 NOT_RESUMABLE，缺省返回 None。
- `test_send_while_settling_times_out_with_retryable_error`（L394-L421）：将 SETTLE_WAIT_SECONDS 调至 0.05 并伪造 _settling 事件，send_message 抛 ACTIVATION_CLOSING 且 message 含 "retry"。

## 依赖与契约
- 被测模块：bookfriend.harness.subagent（SubagentActivationSpec/SubagentError）、harness.subagent.runtime（_tool_call_outcome/SETTLE_WAIT_SECONDS）、harness.tools（ToolDefinition/ToolOutput）、harness.session.types（SessionEvent/SurfaceOp）、harness.llm.types.TextBlock。
- 辅助模块：v1_04_helpers（text_script/tool_script）、v1_08_helpers（child_events/gated_text/make_env/make_root/wait_until）。
- 事件契约：subagent/end 携带 lastAssistantMessage/stopReason；父会话 user/message 的 source.kind 为 subagent-settled。

## 风险与边界
- 直接 patch 私有成员（runtime._watch、runtime._lock、runtime._settling、runtime_module.SETTLE_WAIT_SECONDS），内部结构变动即失效。
- 多处依赖 wait_until 与 threading.Event 门控，存在时序敏感。
- 未覆盖 send_message 的 queue 投递语义与多 sibling 并发收信顺序。
