# src/bookfriend/harness/compaction/pairing.py
- sha256: 22240c79307c5bab5007eb532e037681ea92a658c4650d0c9bcca9daf95672e7
- category: code
- loc: 147
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 在当前 surface（消息面）上校验工具调用与工具结果的配对平衡。
- 为压缩（compaction）提供安全裁剪点：切点前必须闭合所有已开启的 tool/call。
- 检测引用未知调用 id 的 tool/result 等日志损坏情形。

## 关键实现
- `UnbalancedSurfaceError`（L13-L14）：表面前缀无法配对，视为日志损坏。
- `SurfaceEntry`（L17-L24）：seq、event、派生 message、is_system、tool_call_ids 与 tool_result_id。
- `surface_entries`（L27-L58）：按 session.surface_nodes 取事件，缺失 seq 即抛错；用 derive_event_message 派生消息；assistant/message 收集 content 中 tool-call 块 id；tool/result 取 message.toolCallId；system/message 标记 is_system。
- `event_delta`（L61-L74）：assistant/message 的增量为其中 tool-call 块个数，tool/result 恒为 -1，其余 0。
- `balance_profile`（L77-L89）：累积 delta 形成前缀剖面，任一点为负即抛错（结果先于调用）。
- `is_balanced_cut`（L92-L97）：cut==0 视为平衡，否则看 cut-1 处剖面是否为 0。
- `balanced_cut_before`（L100-L106）：把起点左移到前缀平衡处。
- `assert_balanced_region`（L109-L118）：要求区域起点切分平衡且 end_index 处剖面为 0。
- `open_calls_without_results`（L121-L134）：线性累加调用 id，遇到结果则从列表移除；移除失败说明结果引用了未知调用，抛 UnbalancedSurfaceError。

## 依赖与契约
- 依赖 `..session.events.derive_event_message`、`..session.session.Session`、`..session.types.SessionEvent`。
- Session 契约：需提供 surface_nodes、event_at(seq)、events 与 seq。
- 事件契约：tool-call 块须带 id，tool/result 消息须带 toolCallId。

## 风险与边界
- `open_calls_without_results` 用 list.remove 做匹配，复杂度随未闭合调用数线性增长。
- 同一 call id 重复出现不会被判错，只按次数抵消。
- 未发现其他显式风险。
