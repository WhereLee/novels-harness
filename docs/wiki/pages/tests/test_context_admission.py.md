# tests/test_context_admission.py
- sha256: 84a93d72e69731e4e5ad7992ead0a2ddf70b84eeb04d03a70b25b2daa4124e0a
- category: test
- loc: 132
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖系统提示准入：首次承诺写入空头、内容不变不重写、文本变化替换单一 system 头。
- 验证 complete 标记与区段退休（retire）语义。
- 验证压缩事件使 needs_rebuild 置位，重试仅在重建时写 system/message 且 source.reset=True。
- 验证无重建的重试不写入，以及招生状态折叠多区段与 contentIndex 索引。

## 关键实现
- `_session`（L13-L16）/`_assemble`（L19-L20）：构造含 turn/start 的会话并按 turn=1/step 组装 system_updates。
- `test_first_commitment_writes_empty_head`（L23-L30）：空 SystemPrompt 首次写入 content 为单个空文本的 system/message，read_admission.head_seq 指向它。
- `test_unchanged_prompt_is_not_rewritten`（L33-L39）：内容不变时 system_messages 为空、replace_seq 为 None。
- `test_text_change_replaces_single_head`（L42-L56）：文本从 v1 到 v2 时写 1 条 system/message，surface_op 为 replace 覆盖旧头 seq，head_seq 更新。
- `test_complete_flag_and_retirement`（L59-L79）：complete=True 时招生状态 complete 且区段仅 {win}；退休 win 后其从 sections 消失。
- `test_compaction_sets_needs_rebuild_and_retry_only_rebuilds`（L82-L106）：compaction/start、end、summary 之后 needs_rebuild 为 True；带 retry=True 的组装返回 1 条含 source.reset 的 system/message，应用后 needs_rebuild 为 False。
- `test_retry_without_rebuild_never_rewrites`（L109-L113）：无压缩时 retry 不产生 system_messages。
- `test_admission_state_folds_multiple_sections_and_indices`（L116-L132）：两区段按 order 折叠，sections["two"]["contentIndex"] 为 "1"；全部退休时 assemble_system_admission 返回载荷与 replace_seq=head_seq。

## 依赖与契约
- 依赖 bookfriend.harness.context（SystemPrompt、apply_system_update、assemble_system_admission、read_admission）、harness.session（Session、SessionHeader、session.types.SurfaceOp）。
- 契约：system_updates(retry) 返回带 system_messages 与 replace_seq 的更新对象；admission 状态含 head_seq/sections/complete/needs_rebuild。
- 事件契约：system/message 携带 turn/step/message；compaction/summary 需含 compactionId/shadowedRange/shadowedSeqs/shadowedTokenCount/provider/model 才能通过校验。

## 风险与边界
- 断言 contentIndex 为字符串 "1" 且 replace 覆盖单节点，内部编号策略调整会破坏。
- `test_text_change_replaces_single_head` 中先注册再 dispose 的区段操作与 prompt2 的关系依赖实现细节，语义不清时容易误读。
- 未覆盖多轮压缩交替、complete 后又新增区段的组合。
