# tests/test_compaction_transaction.py
- sha256: 60de2fa87ab469f3050a73f230d61fadd78e2b85d97e452737ac68ba12e129c5
- category: test
- loc: 186
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 compact_region 事务序列：compaction/start → compaction/summary → checkpoint 替换 → compaction/end。
- 验证摘要必须严格变小、surface 变更在摘要提交前被拒绝、未配对 start 阻止第二次压缩。
- 验证 flush 失败映射 persistence 错误、手动压缩需要空闲且存在可选范围。
- 验证 selected-span 稳定性允许范围外增长。

## 关键实现
- `_session`（L21-L32）：构造含 turn/start 与两条大用户消息的会话；`_summary`（L35-L40）/`_range`（L43-L45）：摘要输出与基于 TokenMeter 的范围选择。
- `test_transaction_appends_start_summary_replace_end`（L48-L69）：末四事件类型固定为 start/summary/user/message/end；checkpoint 的 source.kind 为 compact-checkpoint 且 surface_op 为 replace；derive_messages 末条来源为 checkpoint；unmatched_compaction_start 为 None。
- `test_summary_must_be_strictly_smaller`（L72-L83）：超长摘要抛 ManualCompactionError code=summary，compaction/end 带 error 载荷。
- `test_changed_surface_rejects_before_summary_commit`（L86-L105）：摘要计算期间追加事件导致 code=changed 且未提交 compaction/summary。
- `test_unmatched_start_blocks_second_compaction`（L108-L138）：线程内压缩持有未配对 start 时，第二次压缩 code=busy；释放后首个压缩成功结束。
- `test_flush_failure_reports_persistence_after_commit`（L141-L152）：flush 抛错时 code=persistence 且 compaction/end 已写入。
- `test_manual_compaction_requires_idle_and_range`（L155-L166）：回合未结束时 compact_now 抛 busy；补写 turn/end 后返回非空结果。
- `test_selected_span_stability_allows_outside_growth`（L169-L186）：stability="selected-span" 下摘要期间追加范围外事件仍成功，result.compaction_id 非空。

## 依赖与契约
- 依赖 bookfriend.harness.compaction（BasicCompactionEngine、CompactSpec、ManualCompactionError、SummaryOutput、compact_region、select_range、unmatched_compaction_start、validate_region）与 harness.meter.TokenMeter、harness.session.Session/SessionHeader。
- 错误码契约：summary、changed、busy、persistence。
- 事务契约：checkpoint 是带 replace 的 user/message，source.kind=compact-checkpoint；compaction/end 必须闭合 start。

## 风险与边界
- 断言依赖 token 估算对 300 字符文本的选择行为，估算公式调整会改变范围。
- 线程用例使用 2 秒 Event 等待，慢环境下可能超时。
- 未覆盖多线程同时请求同一 owner 的并发压缩仲裁细节。
