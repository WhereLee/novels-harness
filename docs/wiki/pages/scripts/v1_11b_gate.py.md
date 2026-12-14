# scripts/v1_11b_gate.py

- sha256: 00baa3cea6aea2b3e900bf6f1d9f96623dd369743713b861ef1e7ee7438a3310
- category: code
- loc: 223
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

V1-11b（S12）总门禁：依次跑 pytest、ruff、`scripts/audit_evidence.py` 证据审计，再校验四份上游证据产物与复审台账，把全部检查结果与 provenance 写入 `docs/harness-v1/V1-11b-gate.json`；任一项不是 passed 即整体 failed（L2-L7 docstring）。运行方式 `python scripts/v1_11b_gate.py`，无参数、无环境变量开关，退出码 0/1（L219）。

## 关键实现

- `run_pytest`（L41-L70）：`python -m pytest -q -rs --no-header -p no:cacheprovider -p no:color`，剥掉 ANSI 后取末行用 `SUMMARY`（L27-L31）解析 passed/failed/skipped/errors/xfailed；ok 要求退出码 0、failed/errors/xfailed 全 0 且 passed>0，失败时附 `stdoutTail` 末 4000 字符（L69）。
- `run_ruff`（L73-L84）：`python -m ruff check src tests`，仅按退出码判定，失败附 stdout/stderr 各 2000 字符。
- `run_audit`（L87-L113）：调用 `scripts/audit_evidence.py`，用 `AUDIT`（L32-L34）抓 `checked/missing_path/bad_range/snippet_miss`；未匹配则四项置 -1 且判 failed；ok 还要求三项计数全为 0。
- `check_artifact`（L116-L139）：读 `docs/harness-v1/<name>.json`，要求 `status=="passed"` 且 `provenance.dirtyCode is False`；`*-conformance.json` 另要求 `totals` 非空且 `totals.failed` 为假。
- `check_ledger`（L142-L164）：读 `V1-11b-review-ledger.json`，要求轮次 ≥3、至少一轮 `verdict=="zero_blocking"`、且所有 findings 的 `fix_commit` 非空（L157）。
- `main`（L167-L219）：先对 src/scripts/tests/web-next/src/pyproject.toml 做 `git status --porcelain`，脏则向 stderr 打 warning 但不中断（L170-L177）；随后顺序执行三项命令检查、四项产物检查与台账（L178-L193）；`ok` 取所有 checks 条目 passed 的合取（L202-L205）；产物含 stage、UTC `generatedAt`、`provenance()`、checks、`elapsedMs`（L206-L213），写文件后打印并返回 0/1。

## 依赖与契约

依赖 pytest、ruff 可被当前解释器以 `-m` 加载，依赖 `scripts/audit_evidence.py` 存在且输出四计数行；通过 `sys.path.insert(0, ROOT/"scripts")` 导入 `evidence_provenance.provenance`（L19-L21）。被校验产物由其它脚本生成：`V1-11b-conformance.json`、`V1-11a-recovery.json`、`V1-11a-e2e.json`、`V1-11a-perf.json`（L184-L189）与 `V1-11b-review-ledger.json`（L143）。CI workflow 未直接调用本脚本。

## 风险与边界

- provenance 在写产物之前采集（L209 与 L214），因此写自身产物不会把 `dirtyCode` 变脏；但任何代码路径未提交改动都会使所有 `check_artifact` 失败。
- 非 git 环境下 `provenance()` 的 `dirtyCode` 为 None，`is not False` 判定会直接失败，属硬绑定。
- 产物检查只信 JSON 里的 `status`/`dirtyCode` 字段，不重跑上游脚本，旧产物同样可通过。
- 审计输出格式变化时计数降级为 -1，与"审计脚本崩溃"不可区分。
