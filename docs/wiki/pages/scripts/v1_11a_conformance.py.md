# scripts/v1_11a_conformance.py

- sha256: c0320fc0ff48ff6aff66c4453bda4336d5c0cd5f9def4b57fb594e6d6ddfa45b
- category: code
- loc: 279
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

V1-11a（C13）汇总脚本：把 C01–C13 一致性矩阵各阶段（跑 pytest、跑前端 vitest、核对既有阶段产物）的结果聚合成单一产物 `docs/harness-v1/<stage>-conformance.json`。计数要求自洽：`collected == passed + failed + skipped + errors`，且跳过只允许出现在 live-LLM 门控处。全部通过返回 0，任一 seed 非 passed 返回 1。

## 关键实现

- 种子表 `PYTEST_SEEDS`（L25-L49）：C01–C13（缺 C08）映射到 `tests/test_harness_v1_*.py` 等 glob；C12 对应 `tests/test_app_v1_10b_*.py`，C13 对应 v1_11a/11b 测试。
- `ARTIFACT_CHECKS`（L51-L67）：C12 需存在 5 个 `V1-10b-*.json`，C13 需存在 6 个 `V1-11a-*` 产物（含 `.jsonl`）。
- `resolve`（L77-L83）：按每个 pattern 的父目录做 `glob`，返回相对仓库根的 POSIX 路径；无命中即视为 missing。
- `run_pytest`（L86-L148）：以 `sys.executable -m pytest -q -rs --no-header -p no:cacheprovider -p no:color` 执行（L92-L101），环境注入 `NO_COLOR/FORCE_COLOR`；剥离 ANSI 后取末行用 `SUMMARY`（L69-L73）解析 passed/failed/skipped/errors/xfailed，用 `COLLECTED`（L74）取 `collected N items`；通过条件 = 退出码 0、failed/errors/xfailed 为 0、collected>0 且等于四项之和、所有 `SKIPPED [` 原因含 `RUN_LIVE_LLM`（L121-L132）；失败时附带 `stdoutTail`（末 4000 字符，L147）。
- `run_vitest`（L151-L191）：在 `web-next` 下 `npx vitest run --reporter=dot`（`shell=True`），用正则从 "Tests N passed"/"Test Files N passed" 行取数，通过条件为退出码 0 且 tests>0。
- `check_artifacts`（L194-L233）：逐产物判断是否存在；`.jsonl` 仅看字节数 > 0；JSON 先取 `status` 字段，缺失时用 `total/passed/failed` 推导，并要求 `provenance.dirtyCode is False` 才算通过（L227-L228）。
- `main`（L236-L275）：按序执行 pytest 种子；C12/C13 在 pytest 通过后再追加产物校验记录；最后追加 vitest 的 C08，若 C13 产物记录缺失则补做。产物写入 `docs/harness-v1/<stage>-conformance.json`，含 `generatedAt`（UTC）、`provenance()`、`seeds`、`totals`。

## 依赖与契约

依赖本仓库 `scripts/evidence_provenance.py` 的 `provenance()`（L20-L21 通过 `sys.path.insert` 引入）、pytest、Node 工具链 `npx vitest`。读写 `tests/`、`web-next/`、`docs/harness-v1/`；`--stage` 默认 `V1-11a`（L23、L240）决定输出文件名。仅使用环境变量 `NO_COLOR`/`FORCE_COLOR` 覆盖，stdout 逐 seed 打印状态并 flush。

## 风险与边界

- 只有"pytest 通过"才追加 C12/C13 产物记录（L247-L249），因此产物校验失败会替换掉该 seed 的结果，pytest 结果本身只保留在 `seeds` 之外的空缺中——单看汇总 JSON 时容易误读为产物阶段整体失败。
- 覆盖写同名产物（L273），重复运行会替换既有证据；`provenance.dirtyCode` 必须为 `False`，脏工作区下必然整体 failed。
- `run_vitest` 使用 `shell=True` 与 `npx`（L154-L163），依赖 PATH 中的 Node 与已安装依赖；未安装 vitest 时只会得到退出码非 0 而无数值，不区分环境错误与测试失败。
- `resolve` 未命中时返回 status=missing 而非失败原因明细（L88-L89），缺少上下文时需自行排查 glob。
