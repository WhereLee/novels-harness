# scripts/v1_10b_mutations.py

- sha256: cb06cbdc3fc393ba8d6daa79f9b73814c9114a8b8386cd1c525eb80071422a21
- category: code
- loc: 207
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

契约 §2 Round B 变异测试：把仓库复制到临时目录，逐条注入 8 条源码变异、跑对应冻结探针测试、再恢复原文件；探针仍通过（变异存活）即整体失败。结果与 provenance 写入 `docs/harness-v1/V1-10b-mutations.json`（L186-L198）。运行 `python scripts/v1_10b_mutations.py`，8/8 被杀死才返回 0（L203）。

## 关键实现

- `MUTATIONS`（L23-L101）：8 条，target 覆盖 `src/bookfriend/app/legacy.py`（M1-M4、M7）、`src/bookfriend/app/runtime.py`（M5-M6）、`src/bookfriend/harness/projection/definitions.py`（M8）；每条含唯一 `old`/`new` 文本锚点与一个 pytest 节点 `probe`。
- `_run_probe`（L106-L124）：`python -m pytest -q --no-header -p no:cacheprovider <probe>`，cwd 为临时副本，`timeout=300`，返回 `(returncode, stdout+stderr 末行)`。
- `main`（L127-L203）：`shutil.copytree` 忽略 `.git/data/docs/web/web-next/.pytest_cache/.ruff_cache/__pycache__`（L128-L141）；同一 probe 的 baseline 只跑一次并缓存（L142-L157），baseline 失败即记 `killed=false` 与 `baseline failed` 并跳过；锚点在目标文件中出现次数必须恰为 1，否则记 `anchor count=N` 且不注入（L158-L170）。
- 注入与恢复（L171-L177）：写入 `original.replace(old, new)`，探针在 `try` 中执行，`finally` 用内存中的 original 回写，保证单条变异不污染后续。
- 结果与判定（L186-L198）：`killed = code != 0`；`status="passed"` 仅当 `killed == len(MUTATIONS)`；payload 含 UTC `generatedAt`、provenance、total/killed/mutations 明细；打印 `mutations status=... killed=x/8` 后按状态返回 0/1。

## 依赖与契约

需要 pytest 能在临时副本中导入仓库包（copytree 保留 src、tests、pyproject.toml），并依赖 `tests/test_app_v1_10b_legacy.py`、`tests/test_app_v1_10b_runtime.py` 中节点 ID 精确存在（L29-L99）。通过脚本目录隐式进入 sys.path 导入 `evidence_provenance`（L20）；产物固定写真实仓库的 `docs/harness-v1/V1-10b-mutations.json`（L21、L195-L198），不写临时副本。

## 风险与边界

- 锚点是源码逐字匹配（含缩进与行尾换行，如 M5/M6 的 old 以 `\n` 结尾）；上游任何改动使 count≠1 即整体 failed，脆弱但方向正确。
- 单条探针上限 300 秒且串行，最坏约 16 次 pytest 运行，整体无超时；超时抛 TimeoutExpired 会中断且不写产物。
- `killed = code != 0` 不区分"被探针断言杀死"与"变异引入语法/导入错误"，后者同样记为 killed。
- 若进程在注入后被强杀，临时目录随 TemporaryDirectory 回收，真实源码不受影响；但 `finally` 之前若写入失败，该条仍会尝试回写。
