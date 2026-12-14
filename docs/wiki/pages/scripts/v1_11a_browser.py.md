# scripts/v1_11a_browser.py

- sha256: 50446e994207050b6b553d501589f0a426f1b17dc82e1f07443d536fc04563de
- category: code
- loc: 387
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

V1-11a S9 端到端脚本：按 web-next 的方式（HTTP 控制面 + `/api/remote.mux` websocket）驱动生产应用，先跑一轮完整提问，再发起第二轮并在中途取消，把每一帧写入 `docs/harness-v1/V1-11a-trace.jsonl`，汇总产物为 `V1-11a-browser.json`。`--serve` 只常驻应用供内置浏览器门禁复用，忽略 stdin，Ctrl+C 退出。

## 关键实现

- 脱敏（L37-L66）：`redact_frame` 深拷贝帧后逐节点替换——`cwd/bookId/corpusFingerprint/title` 置 `<redacted>`，`question` 置 `<question:长度>`，`text/reasoning/signature/thinking` 置 `<键:长度>`，`input/arguments/args` 非空置 `<args:长度>`；`trace`（L69-L77）在 `_trace_lock` 保护下追加一行 JSON。
- `start_app`（L80-L91）：uvicorn 以 daemon 线程跑 `bookfriend.server.app`；`wait_health`（L94-L101）轮询 `/api/health` 最多 90 秒，超时 `SystemExit`。
- `run_flow`（L138-L332）：取 `books[0]` 建会话（空书库即 `SystemExit`，L146-L149）；连接 mux 发 `open`（afterSeq=0）并校验回包类型，再发 `accept`（L174-L197）。
- 第一轮（L199-L254）：POST 消息后按 5 秒超时循环收帧，`assistant_text_for_turn(item, 1)` 取首段文本并记录 `firstTextMs`，`latest_turn` 更新 turn 1 状态，进入 `TERMINAL` 即停；随后 0.8 秒静默排空重复补丁（L228-L238），读 journal 末条校验 `status == "ok"`。
- 第二轮（L256-L311）：提交长问题后 `sleep 1.0`，最多 6 次以 0.5 秒间隔调用 `/api/harness/sessions/{id}/cancel` 直到响应 `cancelled` 为真；再收帧直到 turn 2 状态终态，要求状态属于 `aborted/cancelled/interrupted`，journal 末条状态属于 `cancelled/interrupted`。
- 判定（L288-L331）：checks 覆盖 `mux_open`、两次 `submit_accepted`、`turn1_completed`（==`completed`）、`turn1_has_text`（≥8 字符）、`turn1_journal_ok`、`cancel_requested`、`turn2_observed`、`turn2_cancelled`、`turn2_journal_cancelled`、`disposable_session_deleted`；全为真才是 `passed`。
- `main`（L335-L383）：`--port` 默认 0 时回落 8765（L340）；`finally` 中置 `should_exit` 并 `join(timeout=15)`；退出码由产物 `status` 决定。

## 依赖与契约

需要 httpx、websockets.sync.client、uvicorn 与 `bookfriend.server.app`；`evidence_provenance.provenance` 来自 `scripts/`（L24-L26）。读写：每次运行先清空并重写 `V1-11a-trace.jsonl`（L143），最后写 `V1-11a-browser.json`；仅在请求应用侧产生数据。无环境变量开关，两个问题与 `TIMEOUT_S=180` 硬编码在 L31-L33。

## 风险与边界

- 与 `v1_10b_browser.py` 不同，本脚本没有 `RUN_LIVE_LLM` 跳过分支：无真实模型时必然走失败路径，只能在具备 live 环境的 CI 运行。
- 在真实应用上创建会话并在 `finally` 中删除（L312-L319），删除失败会作为 `disposable_session_deleted` 判假，但异常被吞进 `deleteError`。
- 时序假设较多：1 秒延迟后连续取消、6×0.5 秒重试、0.8 秒静默排空（L228-L238、L262-L272），慢模型下 turn 1 可能尚未开始生成就已进入排空。
- trace 只保留脱敏后的长度标记，answer 文本与问题原文均不落盘，事后无法从 trace 复原内容；并发运行会互相覆盖同一 trace 文件。
