# src/bookfriend/harness/session/surface.py
- sha256: 3cea8c41ed6d806da446e674921e907ea1c2451f643c1cd5f943433511e92964
- category: code
- loc: 100
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 维护会话事件日志之上的有序表面（surface）：只包含产生消息的节点 seq。
- 应用 append 与 replace 表面操作；replace 仅从有序视图移除被遮蔽节点，原始日志仍是事实源。
- 派生当前表面的消息列表并统计 replace 代数。

## 关键实现
- `SessionSurface`（L12-L97）：内部 `_nodes` 列表与 `_generation` 计数；nodes 返回元组副本；generation 表示已应用的 replace 次数（注释 L28-L31）。
- `apply`（L33-L70）：无 surface_op 直接返回；append 追加 seq；replace 要求 start/end 非空，两端必须存在于当前表面且起点不晚于终点，否则抛 SessionValidationError；被遮蔽区间必须全部包含在事件的 source_event_seqs 中；source_event_seqs 必须引用更早的事件（严格小于当前 seq）；通过后把区间替换为单个新 seq 并 generation 加一。
- `apply_all`（L72-L74）：批量应用。
- `append_origin_nodes`（L76-L81）：返回表面中属于 append 型表面事件的 seq 元组。
- `derive_messages`（L83-L97）：按表面顺序取事件，缺失事件抛错，派生消息并过滤 None。

## 依赖与契约
- 依赖 `.events`（derive_event_message/is_append_surface_event）与 `.types`（SessionEvent/SessionValidationError）。
- 事件契约：replace 事件必须提供 surface_op.start_seq/end_seq、source_event_seqs 覆盖全部被遮蔽节点，且 seq 大于所有来源。
- 与 compaction/pruner 的 replace 写法（单节点区间、source 为自身）兼容。

## 风险与边界
- `list.index` 定位端点并对整段列表做切片重建，长表面下每次 replace 为 O(n)。
- 不校验被遮蔽节点的内容类型，任何表面节点都可被替换。
- 未发现其他显式风险。
