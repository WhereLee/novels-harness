# src/bookfriend/harness/jobs/types.py
- sha256: f250558a711e0d3e75ff091bcf504ca5afeeef945374ff0e99ba1d7aa1692d42
- category: code
- loc: 188
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义任务（job）注册表的状态、规格、视图、读取结果与输出来源等词汇表。
- 提供序列化方法（JobChunk.to_dict、JobView.to_dict）供 API 层使用。
- 提供结构化 JobError 与终态判定函数。

## 关键实现
- 状态常量：`JobStatus`（L9）、`JobSettleCause`（L10）、`JobChannel`（L11）、`TERMINAL_STATUSES`/`ACTIVE_STATUSES`（L13-L14）、`is_terminal`（L17-L18）。
- `JobError`（L21-L30）：携带 message、code 与默认名 JobError。
- `JobOutcome`（L33-L40）：生产者给出的终态（completed/killed/failed）及 detail/exit_code/result。
- `JobSourceRead`（L43-L50）：增量读取结果，含 next_offset、lossy 与 spill_path。
- `JobOutputSource`（L53-L58）：以 `read(offset)` 回调为拉取源，可带 channel。
- `JobRun`（L61-L66）：生产者从 run 返回的 done Future 与 cancel 回调。
- `JobSpec`（L69-L80）：注册请求，含 kind、label、run、owner、output_limit_bytes、output 拉取源元组、tool_call 与 scope。
- `JobChunk.to_dict`（L92-L98）：输出 at/text，可选 channel 与 gapBefore。
- `JobView.to_dict`（L121-L149）：输出 id/kind/label/status/startedAt 与嵌套 output(total, earliest)，可选 owner、outputLimitBytes、progress、detail、exitCode、finishedAt、scope 及 output.spillPaths。
- `JobRead`（L152-L159）与 `JobOutputRead`（L162-L168）：分别表示消费式读取与不消费的偏移读取。

## 依赖与契约
- 依赖 concurrent.futures.Future（仅类型）、dataclasses 与 typing。
- 序列化契约采用 camelCase 键（startedAt/finishedAt/outputLimitBytes/gapBefore 等），与 wire 层一致。
- `__all__`（L171-L188）导出全部类型与常量。

## 风险与边界
- 数据类多为 frozen 但 Map 字段（tool_call/scope）仍为可变 Mapping，未做深拷贝。
- 本文件不做状态机校验，状态合法迁移由注册表实现负责。
- 未发现其他显式风险。
