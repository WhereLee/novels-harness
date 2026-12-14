# tests/test_compaction_counterexamples.py
- sha256: 2d45a4391a67b594c29fb56f1a96a7629bffb3f30f071591ed95152a1b7b8037
- category: test
- loc: 130
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖压缩反例：图片摘要块被拒绝、仅 system 的 surface 无可选范围。
- 验证 compaction/end 写入失败时留下未配对 start（事务可被后续恢复识别）。
- 验证摘要模型异常时事务只闭合一次且记录错误、未提交摘要。
- 验证摘要并不变小（反例）时阻止收缩且原消息保持不变。

## 关键实现
- `_FailEndSink`（L18-L28）：append 时对 compaction/end 抛 RuntimeError，模拟关闭阶段写失败；flush/close 为空操作。
- `_session`（L31-L42）：可注入 sink 的会话，含 turn/start 与两条 400 字符用户消息；`_summary`（L45-L50）与 `_range`（L53-L55）为摘要与范围助手。
- `test_image_summary_block_is_rejected`（L58-L72）：frame_summary 对 image 块抛 CompactionError；compact_region 摘要含 image 块时抛 ManualCompactionError code=summary。
- `test_system_only_surface_has_no_range`（L75-L88）：仅 system/message 时 select_range 返回 None。
- `test_close_failure_leaves_unmatched_start`（L91-L100）：关闭失败抛 ManualCompactionError 且 unmatched_compaction_start 非 None。
- `test_summary_error_closes_transaction_once`（L103-L115）：摘要函数抛错时 code=commit，compaction/end 恰好 1 条且 error 文本含 "model down"，start 已配对。
- `test_summary_smaller_counterexample_blocks_shrink_regression`（L118-L130）：摘要 2000 字符反而更大时压缩失败，未产生 compaction/summary，derive_messages 仍为 2 条且首条以 "a" 开头。

## 依赖与契约
- 依赖 bookfriend.harness.compaction（CompactionError、ManualCompactionError、SummaryOutput、compact_region、frame_summary、select_range、unmatched_compaction_start）与 harness.meter.TokenMeter、harness.session.Session/SessionHeader。
- 契约：Session 支持注入 sink（append/flush/close）；frame_summary 只接受 text 类块；错误码 summary/commit 区分校验失败与提交期失败。
- 纯内存测试（关闭失败通过自定义 sink 模拟）。

## 风险与边界
- 依赖 sink 接口形状（append/flush/close）与会话 sink 构造参数名，持久化抽象调整会破坏。
- 断言错误码字符串与 "model down" 文本透传，错误包装方式改变会失败。
- 未覆盖 flush 失败与 append 失败同时发生的双故障路径。
