# scripts/v1_10b_concurrency.py

- sha256: 863adac4228b099890a5056b8a0086ac062574bc155738ef602d7ace15d515ea
- category: code
- loc: 498
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

C6/C7 并发证据脚本：用脚本自持的临界区探针（不 import builder 的 pytest 夹具）复现 6 个竞争场景，再以 13 个定向回归测试作为第二层证据，把调度、交错观测与结果写入 `docs/harness-v1/V1-10b-concurrency.json`。探针全通过且 pytest 无失败才退出 0（L477-L494）。

## 关键实现

- 测试骨架（L51-L67）：`_Library` 只返回单个 `BookRecord` 的 `list/get`；`_new_harness` 在临时根下构造 `ProductionHarness(_Library(record), data_root=root/"data")` 并建 `sessions_dir`。
- `_probe_submit_vs_delete`（L70-L116）：把 `SlowRuntime` 注入 `harness._runtimes[session_id]`，其 `close()` 用 `started/release` 两个 Event 卡住删除线程；删除持锁期间提交应抛 `SessionBusy`，且最终会话文件不存在才算通过。
- `_probe_open_vs_replace`（L119-L166）：`begin_replace` 后由 `end_replace` 阻塞在 `runtime.close`；此时 `open_runtime` 与 `submit` 两个动作都必须得到 `session-busy`。
- `_probe_clear_vs_delete`（L169-L204）：先写入 `turn/start`+`ask/request`，在 `harness._deleting` 含该会话时 `clear_pending_asks` 返回 0，释放后返回 1，末尾事件为 `ask/resolved`。
- `_probe_tombstone_restart`（L207-L254）：删除后 `<id>.deleted` 存在、`book_sessions` 计数为 0、`journal_entries` 抛 `KeyError`；新建 harness `bootstrap()` 后仍不可见，删除未知 ID 返回 `False`。
- `_probe_journal_import_vs_delete`（L257-L328）：猴补 `runtime_module.import_session`（L280-L290，finally 还原于 L313-L314）让导入卡住，同时触发删除；通过条件为原文件不存在、墓碑存在、错误为空或首个错误是 `KeyError`。
- `_probe_clear_vs_import`（L331-L417）：同样猴补导入，使 clear 与 journal 读并发；通过条件为 clear 返回 1、journal 计数 0、`legacy/import`/`ask/request`/`ask/resolved` 各 1 条且导入只发生一次。
- `_run_pytest_cases`（L420-L458）：先读 `tests/test_app_v1_10b_runtime.py` 文本，用 `def <name>(` 判断用例是否存在；存在则逐个 `pytest -q <file>::<case>` 执行（`timeout=300`），取末行为 detail，不存在记 `missing`。
- `main`（L461-L494）：6 个探针在临时目录 `p0..p5` 运行，随后跑 pytest 汇总；`ok = 探针全 passed 且 pytest.failed == 0`，产物含 `provenance`、`probes`、`pytest`。

## 依赖与契约

依赖 `bookfriend.app.runtime` 的 `ProductionHarness`/`SessionBusy`、`bookfriend.library.BookRecord`、`evidence_provenance.provenance`（L21、L25-L29）；`sys.path` 插入 `<root>/src`（L21）。外部命令：`sys.executable -m pytest`（cwd 固定为仓库根，L438）。读取 `tests/test_app_v1_10b_runtime.py`；仅写 `docs/harness-v1/V1-10b-concurrency.json`，其余落在 `TemporaryDirectory`。

## 风险与边界

- 直接改写模块级 `runtime_module.import_session`（L290、L367）并在 finally 还原，若被测代码持有该引用或进程内并行执行其他测试，猴补可能泄漏到其他路径。
- `_run_pytest_cases` 用相对路径 `Path(TEST_FILE).read_text()`（L421）读取，未基于 `ROOT`；不在仓库根启动脚本会直接抛 `FileNotFoundError`。
- 探针依赖私有状态 `_runtimes`、`_deleting`（L90、L182-L185），属白盒断言；`missing` 用例计入 failed（L456），但 detail 为空，失败原因需回看 pytest 输出。
- Event 等待均带 2 秒超时（L87、L136、L285），慢机器上可能因超时而非逻辑错误判失败。
