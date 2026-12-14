# scripts/v1_11a_ui_gate.py

- sha256: cc025f738f700fdfaec0ffe156a36fdfe45ea516208c8ec68e766e6263c76743
- category: code
- loc: 92
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

把人工/in-app 浏览器门禁的观察值固化为证据 JSON：会话 id、journal 状态序列、停止提示数、占位节点数、溢出像素、console 错误数等全部由命令行参数提供，脚本据此算出 12 项 checks 与整体 status，写 `docs/harness-v1/V1-11a-ui-gate.json`。门禁本身由外部交互驱动（L2-L6 docstring），本脚本只负责写证据。退出码 0/1（L88）。

## 关键实现

- 参数（L24-L38）：`--port`（默认 8765）、`--session`（必填）、`--journal-statuses`（逗号分隔，必填）、`--stopped-notes`（必填）、`--placeholder-nodes`、`--overflow-px`、`--console-errors`（默认 0）与五个布尔开关 `--session-deleted/--book-opened/--answer-visible/--stop-button-visible/--stop-clicked`。
- 状态解析（L39）：按逗号切分并丢弃空项，顺序保留（末项用于终态判定）。
- checks（L40-L57）：bookOpened、submitted（statuses 非空）、streamCompleted（含 `ok` 或 `completed`）、answerVisible、stopButtonVisible、stopClicked、stoppedTurnTerminal（末项 ∈ {cancelled, interrupted}）、stoppedNoteVisible（≥1）、noEmptyPlaceholder（==0）、noOverflow（≤1px）、noConsoleErrors（==0）、disposableSessionDeleted。
- 产物（L59-L87）：stage、`mode="in-app-browser"`、UTC `generatedAt`、provenance、`command` 描述串（引用 `scripts/v1_11a_browser.py --serve --port N`）、`page` 模板 `http://127.0.0.1:<port>/books/<book>/sessions/<session>`、checks、observed，以及说明"一次取消只显示一条停止提示（D-89/D-91）、门禁后删除会话"的 notes（L79-L83）；`json.dumps` 后写文件并打印 status。

## 依赖与契约

依赖 `scripts/evidence_provenance.py`（L17-L18 插入 scripts 到 sys.path 后 `from evidence_provenance import provenance`）；写 `docs/harness-v1/V1-11a-ui-gate.json`（L20）。参数语义与 `v1_11a_browser.py` 的 `--serve/--port` 相呼应；本文件产物不在 `v1_11b_gate.check_artifact` 的校验清单内（该清单只有 conformance/recovery/e2e/perf）。

## 风险与边界

- 证据完全自报：脚本不访问浏览器、不读会话或 journal，所有观察值来自参数，误传即直接写成 passed。
- `page` 中的 `<book>` 是字面占位符，未被替换成真实书 id（L69）。
- 布尔开关"出现即通过"，无重复采集或交叉校验；`--stopped-notes` 只校验 ≥1，不校验是否恰好 1。
- 落盘前不做目录创建；git 不可用时 provenance 字段降级为 None，但 ok 判定不读取 `dirtyCode`，因此仍可能给出 passed。
