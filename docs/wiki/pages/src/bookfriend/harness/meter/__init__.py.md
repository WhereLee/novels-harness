# src/bookfriend/harness/meter/__init__.py
- sha256: dd78b60a8ea4e894ca502ed02654a3c9d7945c8d678148c44a4c4de370ad6315
- category: code
- loc: 24
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 作为计量子包门面，聚合字符启发式估算、token 计量器与表面价格折叠三部分。
- 统一导出估算函数、计量类与折叠结构，供压缩与预算判断共用同一套计量口径。
- 用 `__all__` 固定 10 个公开符号。

## 关键实现
- 估算函数再导出（L3-L9）：`estimate_block`、`estimate_message`、`estimate_messages`、`estimate_text`、`estimate_tools`，均来自 `estimate.py`。
- 计量器（L10）：`TokenMeasurement`、`TokenMeter`，来自 `meter.py`。
- 表面价格折叠（L11）：`SurfaceFold`、`SurfacePriceNode`、`fold_surface`，来自 `surface_fold.py`。
- `__all__`（L13-L24）：类名在前按字母序，估算函数与 `fold_surface` 在后，共 10 个名字。

## 依赖与契约
- 仅包内相对导入；导入本模块会加载 meter.py 与 surface_fold.py，二者又依赖 estimate.py。
- docstring（L1）明确本包语义为"字符启发式 token 计量与表面价格折叠"，即不接入真实 tokenizer。
- 契约：所有 token 数值来自 `estimate.py` 的 4 字符约 1 token 规则，跨模块比较必须同源。
- 使用方：`app/runtime.py` L55 导入 `TokenMeter`；测试 `tests/test_compaction_counterexamples.py` L14 与本包交互，`tests/test_compaction_pruner.py` L12 使用 `estimate_message` 与 `fold_surface`。

## 风险与边界
- 门面把估算函数与计量类一同导出，调用方可能绕过 `TokenMeter` 直接估算，导致预算判定与计量器维护的缓存口径不一致。
- `fold_surface` 与估算函数无关却被同置一处，命名上易误认为估算的一部分。
- 本文件不含逻辑，未发现显式风险。
