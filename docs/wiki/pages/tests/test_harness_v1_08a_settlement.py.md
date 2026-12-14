# tests/test_harness_v1_08a_settlement.py
- sha256: 6aae58320273e57e71b52f48b9ab9af887b49659f8d87d0fdbc9f92b95b3a773
- category: test
- loc: 213
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖子代理停止原因映射函数 _stop_reason 对所有 DSH 停止种类的归类。
- 验证错误/超长/结构化输出缺失等子代理失败以自身通知呈现，不污染父回合。
- 验证忙碌父代理以 steer 方式在回合内接收通知（通知 seq 早于 turn/end）。
- 验证子代理 finish 前 send_message 的中转事件与收尾文本剔除。

## 关键实现
- `_notice_texts`（L15-L30）：等待父会话出现 subagent-settled 通知，断言恰好 1 条并返回文本块列表与事件。
- `test_stop_reason_mapping_covers_every_dsh_kind`（L33-L43）：completed 在 cleared 时归 aborted，None 同理；max-tokens/aborted/interrupted/error/blocked/forked 分别映射为 max-tokens/aborted/aborted/error/refusal/error。
- `test_error_child_notifies_parent_without_polluting_it`（L46-L69）：error 脚本子代理 stop_reason=error，通知文本含 "failed before it finished"、source.stopReason=error；父回合事件均为 completed。
- `test_max_tokens_stop_reason`（L72-L86）：FinishChunk(MaxTokens()) 子代理为 max-tokens，通知含 "ran out of room"。
- `test_structured_output_capture_and_missing_capture`（L89-L130）：structured_output 工具调用捕获 {"answer":"42"} 且通知含结构化结果；无捕获时 stop_reason=error 且 diagnostic 含 "structured output was not captured"。
- `test_busy_parent_receives_notice_as_steer`（L133-L179）：阻塞工具让父代理忙碌，子代理完成后通知以回合内注入到达，turn_start 只有 1 次，通知 seq 小于最后 turn/end，回合 completed。
- `test_child_message_to_parent_omits_closing_text`（L182-L213）：send_message 产生 agent-message 中继事件（含 intermediate finding），结算通知提示"sent you a message just before finishing"，且不含收尾文本 "final closing text"。

## 依赖与契约
- 依赖 `v1_04_helpers`（error_script/text_script/tool_script）与 `v1_08_helpers`（make_env/make_root/wait_until）；control_tools=True 时注册子代理控制工具。
- 被测模块：bookfriend.harness.subagent.SubagentActivationSpec、runtime._stop_reason、harness.llm.MaxTokens/FinishChunk、harness.tools.ToolDefinition/ToolOutput。
- 事件契约：source.kind 为 subagent-settled 与 agent-message 的 user/message；结构化输出工具名 structured_output，控制工具名 send_message。

## 风险与边界
- 通知文本断言为英文子串（"failed before it finished" 等），文案改动会导致多处失败。
- 依赖 _stop_reason 私有函数与 threading 门控（gate/entered），慢环境下 5s 等待可能超时。
- 结构化输出仅覆盖成功与缺失两支，未覆盖 schema 校验失败的输出内容。
