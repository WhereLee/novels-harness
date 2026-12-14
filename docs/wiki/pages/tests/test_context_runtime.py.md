# tests/test_context_runtime.py
- sha256: 76c79dd64f17cbe346a1af66c8a38032ca80aeb1fc3aaaf481853d8db591ae50
- category: test
- loc: 68
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 RuntimeContextProjection 的变更检测：仅在上下文变化时产生新消息。
- 验证空上下文写入 CLEARED_TEXT、闭合标签被转义、source.sections 为空。
- 验证 surface 替换（压缩检查点）后保留上下文节点被清空并可重新投影。

## 关键实现
- `_session`（L12-L13）：SessionHeader(id="runtime", created_at=0) 的基础会话。
- `test_projects_once_and_only_on_change`（L16-L27）：首次投影返回含 T1 的 user 消息；把该消息 append 进会话后相同上下文再投影返回 None；上下文变为 T2 时重新生成消息。
- `test_empty_context_writes_cleared_and_escapes_close_tag`（L29-L38）：含 "</system-reminder>" 的上下文被转义为 "&lt;/system-reminder&gt;"；空元组投影得到正文等于 CLEARED_TEXT 且 source.sections 为 []。
- `test_surface_replacement_clears_retained_context`（L41-L62）：投影消息 append 后 retained[0] 记录其 seq；再 append 一条带 source.kind="compact-checkpoint"、SurfaceOp("replace", seq, seq) 与 source_event_seqs=(seq,) 的消息，断言 retained[0] 变为 None 且可重新投影（返回非 None）。
- `test_render_context_sections_filters_empty`（L65-L68）：render_context_sections 过滤纯空白值，保留 ("a","x") 与 ("c","y")。

## 依赖与契约
- 被测模块：bookfriend.harness.context 的 CLEARED_TEXT、RuntimeContextProjection、render_context_sections；会话与 SurfaceOp 来自 bookfriend.harness.session。
- 会话契约：append 支持 surface_op 与 source_event_seqs 关键字；retained 为可观察的 seq 列表。
- 投影消息结构：content[0].text 承载上下文正文，source.sections 记录来源小节。

## 风险与边界
- 断言绑定 retained 列表下标与 None 哨兵值，内部记账方式改变即失败。
- 转义规则只验证闭合标签一种，其它需要转义的字符未覆盖。
- 未覆盖多节点保留、并发投影或投影后再次替换的组合。
