# src/bookfriend/architecture.py
- sha256: 3f04f6363ad383acc2986076437a3d7e788e39cb861dd445eb840e76fda006d8
- category: code
- loc: 153
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 对 bookfriend 包做依赖图审计：按层聚合模块为节点、检测非法边与循环依赖。
- 为脚本与测试提供可复用的 scan/violations/cycles/summarize 接口。
- 以冻结基线登记存量循环债务，区分新违规与已知债务。

## 关键实现
- `LAYERED`（L9）：声明分层包 app/harness/domains；`ILLEGAL_EDGES`（L10-L16）列出禁止的层间依赖（app→server、harness→app/server、domains→app/server）。
- `ACCEPTED_BASELINE`（L20-L30）：四条以 tools.py 为中心的存量循环债务字符串，注释说明治理策略为冻结基线、禁止新增。
- `Edge`（L33-L36）：frozen slots 数据类。
- `_node`（L39-L45）：把模块名归并为 `bookfriend.<第二段>` 节点，不足两段归为 bookfriend。
- `_package_parts`/`_resolve_relative`（L48-L62）：相对导入解析，level 超出包深返回 None。
- `_imports`（L65-L79）：ast 解析文件，收集 Import 与 ImportFrom 的模块名，相对导入先做解析。
- `scan`（L82-L99）：遍历 root/bookfriend 下所有 .py（跳过 __pycache__），__init__ 去尾，仅保留以 bookfriend 开头且非同节点的边，返回按 (source, target) 排序的列表。
- `violations`（L102-L111）：报告非法边、非 `bookfriend.__main__` 对 server 的导入，以及全部循环。
- `cycles`（L114-L141）：DFS 三色法找环，以 cycle[:-1] 为键去重。
- `summarize`（L144-L153）：输出节点、边数、violations 与 baseline_debt、new_violations。

## 依赖与契约
- 仅依赖 ast、dataclasses、pathlib；被脚本/测试直接调用，无运行时外部依赖。
- 契约：scan 期望 root 下存在 bookfriend 包目录；cycles 输出首尾同名的节点序列。

## 风险与边界
- `_node` 的两个分支返回值相同（L41-L44），LAYERED 判定实际不起作用，属可见冗余。
- 只做静态 import 扫描，不识别动态导入（importlib 等）。
- 基线匹配依赖精确字符串，任何循环路径文字变化都会表现为新违规。
