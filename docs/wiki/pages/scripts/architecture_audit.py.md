# scripts/architecture_audit.py

- sha256: a345c9ddf6b9768785aff1f6bb73c5e69b37fb4bacc64d9734d323fcde955122
- category: code
- loc: 20
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

输出 bookfriend 包依赖图审计结果；存在基线外违规时退出码 1（L2）。运行 `python scripts/architecture_audit.py`，无参数、无环境变量；唯一输出是 stdout 上的 JSON，不写文件。

## 关键实现

- `main`（L12-L16）：`root = Path(__file__).resolve().parents[1] / "src"`（L13），即扫描 `src` 目录。
- 扫描与汇总（L14-L15）：`summarize(scan(root))`；`scan`（src/bookfriend/architecture.py L82）返回边集，`summarize`（同文件 L144）返回 `nodes/edges/violations/baseline_debt/new_violations`。
- 输出（L15-L16）：`json.dumps(report, ensure_ascii=False, indent=2)` 直接 `print`；`return 1 if report["new_violations"] else 0`，即只看基线外新增违规，已接受的基线债务不改变退出码。
- 入口（L19-L20）：`raise SystemExit(main())`，审计结论即进程退出码。

## 依赖与契约

依赖 `bookfriend.architecture` 模块内的规则与 `ACCEPTED_BASELINE` 基线集合（summarize 用它切分 `new_violations`）。脚本**不插入** `sys.path`，因此要求 `bookfriend` 已安装（例如 `pip install -e ".[dev]"`）或显式设置 `PYTHONPATH=src`，与同目录其它脚本（`sys.path.insert(0, ROOT/"src")`）不同。CI workflow 中未发现对本脚本的调用。

## 风险与边界

- 结论口径完全取决于 `architecture.py` 中的基线与违规规则：往基线里加条目即可让退出码变 0，脚本层不做校验。
- 未捕获导入或扫描异常：包不可导入、`src` 结构异常时抛栈退出，非零但不区分"审计崩溃"与"发现新违规"。
- 结果只打印到 stdout，不落盘、不含 provenance，无法作为可追溯证据文件复用。
- 无参数可选：无法只看某一子包或输出到指定路径。
