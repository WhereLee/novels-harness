# src/bookfriend/harness/compaction/types.py
- sha256: c99a38d4f3ea52a3187c3ecc43ad9e03072a72445350dad775cd7b971acfde69
- category: code
- loc: 131
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义压缩（compaction）的配置、结果与错误分类。
- 由 CompactSpec 推导消息预算、压力阈值与保留 token 数，并强制 retain 低于阈值。
- 提供摘要输入/输出与裁剪结果的冻结数据结构。

## 关键实现
- `CompactionError`（L9-L14）：带默认 code "compaction" 的自动压缩失败。
- `ManualCompactionError`（L17-L22）：CODES 固定为 busy/cancelled/changed/summary/commit/persistence。
- `TargetPressureConfigError`（L25-L26）：retain 必须严格低于压力阈值的配置错误。
- `CompactSpec`（L29-L79）：字段含 context_window、reserved_completion、headroom、threshold_ratio(0.8)、retain_ratio(0.16)、retain_tokens、compaction_retries、max_overflow_retries、summarizer_provider/model、summary_max_tokens(2048)。
- `CompactSpec.__post_init__`（L43-L58）：窗口为正；保留位与余量为非负；threshold_ratio 在 (0,1)；retain_ratio 在 [0,1)；message_budget 必须为正；retain 必须小于 threshold。
- 属性：`message_budget`（L60-L62）= window−reserved−headroom；`pressure_budget`（L64-L66）等于 message_budget；`threshold`（L68-L73）= min(window*ratio, pressure_budget)；`retain`（L75-L79）优先 retain_tokens，否则 threshold*retain_ratio 取整。
- `CompactionResult`（L82-L91）：记录压缩 id、区间 seq、摘要块与被遮蔽的范围/seq/令牌数。
- `SummaryOutput`/`SummaryInput`/`PruneResult`（L94-L119）：摘要输出含 provider/model/max_tokens/usage/raw_output 与 llm_stream_call 标记；输入为 messages+tools；裁剪结果含 shadowed_seq 与 replaced。

## 依赖与契约
- 仅依赖 dataclasses 与 typing。
- 契约：CompactionResult 的 shadowed_range 为 (start, end) 二元组；ManualCompactionError 的 code 由上层在稳定码集合中选用。

## 风险与边界
- `pressure_budget` 与 `message_budget` 恒等（L64-L66），是冗余别名，修改其一不会影响另一语义。
- `threshold` 用 context_window 比例计算却与 pressure_budget 取 min，若 headroom 很大阈值会被预算截断。
- 未发现其他显式风险。
