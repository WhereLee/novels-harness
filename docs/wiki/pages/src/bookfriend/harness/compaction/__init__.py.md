# src/bookfriend/harness/compaction/__init__.py
- sha256: 4d3e5ae9f4591e93b8a377773d9cd422044f1d9fa49824b641a5f84c0b5ca8c7
- category: code
- loc: 68
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 作为上下文压缩子包门面，聚合配对、区间选择、摘要器、剪枝器与引擎五个部件。
- 统一导出压缩相关的错误类型、结果类型与常量（指令文本、标记、前言）。
- 用 `__all__` 固定 31 个公开符号，供 app 层装配压缩能力。

## 关键实现
- 引擎（L3）：`BasicCompactionEngine` 与 `MODEL_SWITCH_COMPACTION_FAILED`。
- 配对（L4-L11）：`SurfaceEntry`、`UnbalancedSurfaceError`、`assert_balanced_region`、`balance_profile`、`open_calls_without_results`、`surface_entries`。
- 剪枝（L12）：`MARKER`、`PruneConfig`、`prune_content`、`prune_session`。
- 区间（L13-L23）：`PREAMBLE`、`RangeChangedError`、`SelectedRange`、`compact_region`、`frame_summary`、`inspect_open_turn`、`select_range`、`unmatched_compaction_start`、`validate_region`。
- 摘要器（L24）：`INSTRUCTION`、`LlmSummarizer`。
- 类型与错误（L25-L34）：`CompactSpec`、`CompactionError`、`CompactionResult`、`ManualCompactionError`、`PruneResult`、`SummaryInput`、`SummaryOutput`、`TargetPressureConfigError`。
- `__all__`（L36-L68）：按字母序罗列 31 个名字。

## 依赖与契约
- 仅包内相对导入，导入本模块即加载 engine/pairing/pruner/region/summarizer/types 全部实现。
- 词汇契约体现压缩流水线：先 `surface_entries` + 配对校验，再 `select_range`/`validate_region`，后 `LlmSummarizer` 产出 `SummaryOutput`，最终由引擎返回 `CompactionResult`。
- 使用方：`app/runtime.py` L37 起从本包导入压缩部件；测试 `tests/test_compaction_counterexamples.py`、`test_compaction_pruner.py`、`test_compaction_region.py` 均经本门面导入。
- `MARKER` 与 `PREAMBLE`、`INSTRUCTION` 三个文本常量经此对外，属于可观察输出格式的一部分。

## 风险与边界
- 门面重且宽，压缩算法任一模块的导入期问题会阻断整个子包。
- 同名的 `ManualCompactionError` 与 `CompactionError`、`TargetPressureConfigError` 并列导出，异常归类需查 `types.py` 确定继承关系，本文件不体现。
- 本文件不含逻辑，未发现显式风险。
