# tests/test_harness_v1_08a_runtime.py
- sha256: 161a85fc97f502befe1fa87d7286eda3ece1af714819b0bcd6d8550c002c09eb
- category: test
- loc: 320
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖子代理命名规则与 NameReservations 的自动命名、重名释放与非法名拒绝。
- 覆盖激活生命周期：spawn 结算、descriptor/start/end 事件、catalog 与 settled 通知唤醒空闲父代理。
- 覆盖并发约束：重复 child_id、深度限制、容量限制、dispose 中断与父轮取消不波及子代理。

## 关键实现
- `test_agent_name_rules`（L26-L33）：小写连字符名合法；根名、单字母大写、前导连字符、超 33 字符、下划线名非法。
- `test_names_reserve_auto_and_duplicate`（L36-L50）：自动命名 agent-1/agent-2；重复预留抛 DUPLICATE_AGENT_NAME；释放后可复用；保留名 "lead" 抛 INVALID_AGENT_NAME。
- `test_spawn_settles_and_notifies_idle_parent`（L53-L114）：子事件首条为 subagent/descriptor（mode=continuable、provider=spawn、label 透传），末条 subagent/end 且 runId 一致；父会话出现 subagent/catalog（name/childId）与 user/message（source.kind=subagent-settled，文案含 "Background subagent researcher finished"、"Its closing message:" 与结论文本），并触发父 turn/start。
- `test_parent_stays_busy_and_child_finishes_later`（L116-L147）：父代理 busy 期间子代理经门控延后完成，父轮正常结束，随后仍收到 settled 通知。
- `test_duplicate_child_id_and_depth`（L149-L186）：重复 child_id 抛 DUPLICATE_CHILD；以子代理为父再 spawn 抛 DEPTH_EXCEEDED（max_depth=1）。
- `test_capacity_limit`（L188-L221）：max_active=1 时第二个激活抛 ACTIVATION_LIMIT_REACHED，首个结算后可再启动。
- `test_dispose_interrupts_child`（L223-L254）：dispose 后 stop_reason=aborted，子事件含 interrupted/aborted 的 turn/end 且末事件 subagent/end.stopReason=aborted。
- `test_parent_turn_cancel_does_not_kill_child`（L256-L320）：父轮被 AgentCancelCause("user") 取消后子仍 completed；随后 send_message 触发第二 epoch，subagent/start 与 end 各计 2 次，且产生第二条 settled 通知。

## 依赖与契约
- 被测模块：bookfriend.harness.subagent（NameReservations/ROOT_AGENT_NAME/SubagentActivationSpec/SubagentError/is_agent_name）、harness.agent.types.AgentCancelCause。
- 辅助模块：v1_08_helpers（child_events/event_types/gated_text/make_env/make_root/wait_until）、v1_04_helpers.text_script。
- 事件契约：subagent/descriptor 需含 version/mode/provider/label；subagent/start 与 subagent/end 共享 runId；父侧 catalog 携带 name 与 childId。

## 风险与边界
- 依赖 threading.Event 门控与 wait_until，激活超时设为 5-15s，调度抖动可能导致偶发失败。
- 断言绑定英文通知文案（"Background subagent ... finished"、"Its closing message:"），文案变更即失败。
- 未覆盖祖先链中断（ancestor kind）传播、max_depth 大于 1 的多层树与工具过滤交互。
