# tests/test_harness_v1_01_events.py
- sha256: 2606c577bf2d12e9a17be1d8d1d60713c3902dd99432ac7cc91b470263677d58
- category: test
- loc: 240
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 Session 事件追加的 seq/时间单调、json_value 的无损性与非 JSON 拒绝。
- 验证未知事件类型 fail-closed、ignorable 逃逸口、surface 替换范围与元数据校验。
- 验证批量 append 原子性、模型历史与人类 transcript 在 replace 后分叉。
- 验证已提交事件深度冻结、header 元数据 JSON 约束、append_committed 先校验后入内存。

## 关键实现
- `make_session`（L21-L28）/`assistant_v1`（L31-L47）：会话与 assistant 消息构造器，后者可附带 tool-call 块与 stream 记录。
- `test_append_assigns_contiguous_seq_and_time`（L50-L64）：seq 为 [0,1,2,3]，time 非降，session.seq=4，surface_nodes=(1,2)，derive_messages 角色序列为 user/assistant。
- `test_json_value_is_lossless_and_rejects_non_json`（L67-L76）：元组转列表；set、NaN、-0.0、非字符串键抛 TypeError。
- `test_unknown_event_type_fails_closed_unless_ignorable`（L79-L85）：未知必需类型抛 UnknownSessionEventTypeError，ignorable=True 可写入。
- `test_surface_replace_must_cover_existing_nodes`（L88-L97）/`test_replace_requires_every_shadowed_node`（L158-L168）：replace 越界或漏覆盖被遮蔽节点均抛 SessionValidationError。
- `test_non_surface_event_rejects_surface_metadata`（L100-L107）：turn/start 携带 surface_op 被拒。
- `test_batch_validation_is_atomic`（L110-L127）：批量中一条非法时整体失败，session.seq 保持 0。
- `test_model_history_and_human_transcript_diverge_after_replace`（L130-L155）：compact 产出的 replace 记录含 op/startSeq/endSeq 与 sourceEventSeqs；derive_messages 只剩摘要，而默认 registry 的 transcript 仍保留旧问题与旧回答。
- `test_assistant_message_cannot_cite_source_events`（L171-L179）：assistant/message 带 source_event_seqs 被拒。
- `test_session_event_rejects_surface_type_without_op`（L182-L189）/`test_surface_op_and_ignorable_are_type_checked`（L208-L224）：缺 surface_op 或类型错误均抛 SessionValidationError。
- `test_committed_event_data_is_deeply_frozen`（L192-L200）：事件 data 与嵌套 content 赋值抛 TypeError，`__ior__` 也被拒。
- `test_header_metadata_must_be_json`（L203-L205）：metadata 含 set 抛 TypeError。
- `test_append_committed_validates_surface_before_memory`（L227-L240）：非法批量提交后 seq 停在 1。

## 依赖与契约
- 依赖 bookfriend.harness 顶层导出（Session、SessionEvent、SessionHeader、SurfaceOp、default_registry、json_value、text_message）与 session.types 的 EventInput、SessionValidationError、UnknownSessionEventTypeError。
- 契约：surface 事件（user/message、assistant/message 等）必须携带 surface_op；replace 需覆盖全部被遮蔽节点并声明 sourceEventSeqs。
- 无文件与网络依赖，全部内存会话。

## 风险与边界
- 断言依赖文本消息 data 结构（role/content）与 transcript 投影字段名，事件 schema 演进会破坏大量断言。
- 冻结语义测试依赖自定义冻结 dict 的 TypeError 行为，实现替换为 MappingProxy 等会改变异常类型。
- 未覆盖 append_events 成功路径的时间赋值细节。
