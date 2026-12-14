# src/bookfriend/harness/projection/__init__.py
- sha256: 7d0479d077be72e4119a8150e57bc28b0779d55d48e35108f38e937e0c0cd7b0
- category: code
- loc: 21
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 作为投影子包门面，导出五个默认会话投影类与注册表相关符号。
- 把 `definitions.py` 的具体投影与 `registry.py` 的折叠驱动集中到一处导入面。
- 用 `__all__` 固定 8 个公开符号。

## 关键实现
- 具体投影（L3-L9）：`ActiveTurnProjection`、`LatestTurnProjection`、`PendingAskProjection`、`SessionListProjection`、`TranscriptProjection`。
- 注册表符号（L10）：`ProjectionDefinition`、`ProjectionRegistry`、`default_registry`。
- `__all__`（L12-L21）：八个名字按字母序排列。
- docstring（L1）仅一句"Session projections."，未说明折叠契约细节，契约内容在 `registry.py`。

## 依赖与契约
- 仅包内相对导入，导入本模块即加载 definitions.py（五个投影实现）与 registry.py。
- 契约：`default_registry()` 装配的正是本文件导出的五个投影（见 `registry.py` L70-L78），因此两侧的类名必须保持一致。
- 使用方：本包被 `harness/__init__.py` L3 间接使用（引入 `ProjectionRegistry`/`default_registry`）；`jobs/projection.py` 与 `subagent/projection.py` 直接引用 `registry` 模块而非本门面。
- 投影键（`key`）不在本文件定义，由各投影类自带。

## 风险与边界
- 门面与 `registry.default_registry()` 的投影清单是两处独立维护，新增投影若只改一处会出现装配缺失。
- 本文件不暴露投影键常量，调用方需实例化投影或读源码才能得知键名。
- 本文件不含逻辑，未发现显式风险。
