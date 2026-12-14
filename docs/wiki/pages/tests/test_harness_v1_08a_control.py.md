# tests/test_harness_v1_08a_control.py
- sha256: 1057b2596d6c6d08470ea4670b60844156d245593915c7374be7e8e9691a3e1c
- category: test
- loc: 156
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 验证 subagent 委派工具立即返回、父代理继续执行并写入 subagent/catalog。
- 验证 interrupt_agent 的权限矩阵：兄弟与自身越权被拒，父代理可中断同名子代理。
- 验证 wait_for_input 超时返回 True、新输入到达返回 False。
- 验证 wait_agent 工具拒绝越界 timeout_ms。

## 关键实现
- `_user`（L14-L15）：构造带 id 的用户消息字典。
- `test_delegate_tool_returns_immediately_and_parent_continues`（L18-L58）：父代理先调用 subagent 工具并继续输出 "parent continued"；catalog 恰好 1 条且 child 在 runtime 中存活；tool/result 无 error 且文本含 "started subagent"；放行门控后子代理结束并出现 "researcher finished" 通知。
- `test_interrupt_authority_matrix`（L61-L121）：子代理 b 尝试中断 c、c 尝试中断自身时异常 code 为 UNAUTHORIZED；父代理通过 interrupt_agent 中断 sibling-a 成功（tool/result 无 error），a 为 aborted，b/c 在放行后分别 completed/存活完成。
- `test_wait_for_input_timeout_and_new_input`（L124-L141）：timeout_ms=100 时约 0.09s 以上返回 True；后台 50ms 后写入 next-step 时 2000ms 等待返回 False。
- `test_wait_tool_rejects_out_of_range_timeout`（L144-L156）：wait_agent 工具 timeout_ms=5000 抛 ToolRuntimeError code=INVALID_ARGS。

## 依赖与契约
- 依赖 `v1_04_helpers`（text_script、tool_script）与 `v1_08_helpers`（gated_text、make_env、make_root、wait_until）；control_tools=True 注册控制工具（subagent、interrupt_agent、wait_agent）。
- 被测 API：runtime.start_activation(SubagentActivationSpec)、runtime.interrupt(child_id, cause)、runtime.wait_for_input(agent, timeout_ms, root_call_id)、runtime.live_agent。
- 事件契约：interrupt 原因以 {"kind": "ancestor", "agent": ...} 传递；通知文本含 "finish(ed)" 形式的消息。

## 风险与边界
- 时间断言（>= 0.09s 与 < 2s 隐含）依赖调度精度，负载高时可能抖动。
- UNAUTHORIZED 通过 getattr(exc, "code", None) 读取，异常类型契约较宽松。
- 未覆盖 wait_for_input 被取消或 agent 不在 runtime 中的分支。
