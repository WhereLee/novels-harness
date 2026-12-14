# tests/test_harness_v1_01_repair.py
- sha256: e2b80c27770aee198637f0838219c82a704a2206c3141232fd577a02a2169029
- category: test
- loc: 156
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 open_turn_closers 对未闭合回合的修复事件序列与工具结果错误码。
- 验证已发 tool/call 的工具补 TOOL_OUTCOME_UNKNOWN、未发调用补 TOOL_NOT_STARTED。
- 验证平衡日志无需修复、只读打开修复但不落盘、可写打开修复后重开保持平衡。
- 验证修复后 activeTurn 投影为空、latestTurn 为 interrupted。

## 关键实现
- `make_session`（L18-L19）/`assistant_with_call`（L22-L39）/`open_turn`（L42-L58）：构造含 turn/start、step/start、带 tool-call 的 assistant/message 与可选 tool/call 的开放回合。
- `open_turn_closers` 结果（L61-L75）：返回 [tool/result, step/end, turn/end]，tool/result error.code 为 TOOL_OUTCOME_UNKNOWN、surface_op 为 append、source_event_seqs 为 (3,)；turn/end reason.kind 为 interrupted；seq 为 4/5/6 且 time 与最后事件相同。
- `test_repair_closes_unstarted_tool_call_with_not_started`（L78-L88）：缺 tool/call 时错误码为 TOOL_NOT_STARTED，source_event_seqs 为空元组。
- `test_balanced_log_needs_no_closers`（L91-L96）：正常闭合回合返回空列表。
- `test_writable_open_repairs_and_reopen_is_balanced`（L99-L156）：只读打开后 read() 仍返回 4 条持久事件，但内存事件末尾补了三条关闭事件，persisted_event_count=4；投影 activeTurn 为 None、latestTurn.status 为 interrupted；可写打开落盘修复（tool_result.source_event_seqs=(3,)），再次写打开无需新修复。

## 依赖与契约
- 依赖 bookfriend.harness 顶层导出（JsonlSessionPersistence、Session、SessionHeader、SurfaceOp、TOOL_NOT_STARTED、TOOL_OUTCOME_UNKNOWN、default_registry、open_turn_closers、text_message）。
- 文件契约：JsonlSessionPersistence 以 tmp_path 存储；persisted_event_count 区分落盘与内存修复事件。
- 事件契约：修复产生的 tool/result 携带 error.code，且只在 open turn 上触发。

## 风险与边界
- 断言修复事件的精确 seq（4/5/6）与 source_event_seqs 索引，前置事件增删会连锁失效。
- 只读打开不落盘的语义与 persisted_event_count 强绑定，持久化层重构需同步。
- 未覆盖多工具并行未闭合与 step/start 缺失等更复杂残局。
