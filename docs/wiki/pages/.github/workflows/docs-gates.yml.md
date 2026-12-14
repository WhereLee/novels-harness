# .github/workflows/docs-gates.yml

- sha256: c98e325e93272f85e4d1e19edc30305dab920e6dbfcd4b6fa45d8bf7ef22f123
- category: config
- loc: 31
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

`docs-gates` 工作流：作为独立门禁补齐文档与脚本侧的校验，运行锚点清单门禁与资源预算门禁两个 Python 脚本，防止文档与 compose/Kafka 资源声明漂移。

## 关键实现

- 触发（L3-L6）：`push.branches: [main, feat/foundation]` 与 `pull_request`；未设置 `paths` 过滤。
- 设计说明（L8-L13）：L8 声明“补齐 docs/** 与 scripts/** 触发路径”；`anchors_gate` 校验锚点清单完整性（57 个 ID、阶段列、DECISIONS V2-D05 冻结哈希）且仅用标准库；`resource_budget_check` 校验预算文档与 compose 限额全集 / Kafka 堆，并拒绝 prod overlay 内任何资源声明；G0-O 起 overlay 走 PyYAML 结构化递归扫描（含 `<<` 合并键），本地缺 PyYAML 时回退行扫描并告警；两者无网络依赖（pip 安装除外）。L13 注明“本地通过不等于 CI 已通过”。
- 权限（L14-L15）：`permissions.contents: read`。
- job `docs-gates`（L17-L31）：`ubuntu-latest`；`actions/checkout@v7`（L22）；`actions/setup-python@v6` 固定 Python 3.12（L23-L25）；`python -m pip install pyyaml==6.0.3` 固定版本（L27）；先跑 `python scripts/anchors_gate.py`（L29），再跑 `python scripts/resource_budget_check.py`（L31），任一非零即 job 失败。

## 依赖与契约

- 依赖 `scripts/anchors_gate.py`：其导入仅为 `argparse`/`hashlib`/`re`/`subprocess`/`sys`/`datetime`/`pathlib`，与 L9-L10“仅标准库”的声明一致。
- 依赖 `scripts/resource_budget_check.py`：该脚本 L25-L28 以 `try: import yaml` + `except ImportError` 降级，L355-L359 在 `yaml is None` 时打印回退告警，与 L11-L12 的描述对应。
- PyYAML 版本由本 workflow 固定为 6.0.3，是 CI 与本地结论可能分歧的唯一外部依赖。
- 两个脚本均以仓库根为工作目录（未设 `working-directory`），路径解析依赖仓库根相对位置。

## 风险与边界

- L8 声称“补齐 docs/** 与 scripts/** 触发路径”，但 `on` 中没有任何 `paths` 过滤，实际效果是任意 PR 与两个分支的 push 全量触发；语义上是覆盖更宽而非定向触发，注释与实现表述不完全一致。
- 本地未安装 PyYAML 时 `resource_budget_check.py` 走行扫描回退，覆盖面小于 CI 的结构化扫描，可能出现本地通过而 CI 失败。
- 门禁只在 Python 3.12 上验证，其他解释器行为未覆盖；`pip install pyyaml==6.0.3` 为唯一联网步骤。
- 两个门禁串行于同一 job，前者失败会掩盖后者的结果，需分别看步骤结论定位问题。
