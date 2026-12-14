# scripts/v1_11a_perf.py

- sha256: f4601fc1dd7b287c293b7a2f3971ae07b3d0a23eb41f4ef587b9951c7189b96e
- category: code
- loc: 497
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

V1-11a 性能预算脚本，三项带硬预算的测量：首帧（Playwright 打开会话到 handle 可见 ≤2000ms）、首 token（仅 live，POST 到 mux 收到首段 assistant 文本 ≤30000ms）、长会话（合成 300 轮，快照 ≤2000ms、journal ≤1500ms、列表 ≤500ms）。任一次采样超预算即整体失败；结果写 `docs/harness-v1/V1-11a-perf.json`，并记录 p50/max 以免均值掩盖离群值。

## 关键实现

- 服务管理（L49-L114）：`free_port` 绑定 0 端口取空闲端口；`start_server` 在 daemon 线程跑 uvicorn（`bookfriend.server.app`），`wait_server` 以 `/api/books` 轮询最多 90 秒；`redact_health` 白名单裁剪健康字段（L102-L107）；`stop_server` 置 `should_exit` 后 `join(timeout=15)`。
- `measure_first_frame`（L122-L210）：遍历书库各会话取 `message_count` 最大者，无任何会话时新建一次性会话（L141-L150）；连跑 3 次 `node web-next/e2e/perf-first-frame.mjs <base> <navPath> <channel>`（channel 取 `PLAYWRIGHT_CHANNEL`，默认 `chrome`，L168），取 stdout 末行 JSON 的 `ms`；失败输出截末 1500 字符入 `failures`；通过条件为 3 个样本齐、最大值 ≤2000、且一次性会话删除成功。
- `_first_token_ws`（L213-L278）：异步连接 `/api/remote.mux`，`open`/`accept` 握手后记录起点，POST 消息（仅接受 200/202），在预算 +5 秒截止前消费 `item` 帧，首个含非空文本的 assistant 投影返回耗时毫秒。
- `measure_first_token`（L281-L338）：`RUN_LIVE_LLM != 1` 时返回 `status="skipped"` 且不计入门禁（L283-L286）；否则 3 轮新建会话→测量→finally 删除，`provider`/`model` 缺省回落 `BOOKFRIEND_MODEL` 或 `mimo-flash`（L323-L328）。
- `measure_long_session`（L341-L448）：临时目录内建 `ProductionHarness` 与 `BookRecord`，写入 300 轮 `turn/start`+`user/message`+`assistant/message`+`turn/end` 后 `_register_read`；分别对 `service.snapshot`、`journal_entries`、`book_sessions` 计时 3 次；通过条件为 journal 条目 300 且全部样本不超各自预算；异常以 traceback 末 3000 字符返回 failed（L442-L446）。
- `main`（L451-L493）：服务器 90 秒未就绪直接产出 failed 产物；否则依次测量并打印状态，门禁集合为 `[first_frame, long_session]`，首 token 非 skipped 才追加（L471-L473）；产物在 `finally` 停服之后统一落盘，退出码与 `status` 一致。

## 依赖与契约

依赖 `node` 与 `web-next/e2e/perf-first-frame.mjs`、Playwright 浏览器通道、`uvicorn`、`bookfriend.server.app`、`bookfriend.app.runtime.ProductionHarness`、`bookfriend.library.BookRecord`、`websockets`；`evidence_provenance.provenance` 来自 `scripts/`（L35-L37）。环境变量：`RUN_LIVE_LLM`、`PLAYWRIGHT_CHANNEL`、`BOOKFRIEND_MODEL`。读写：仅写 `docs/harness-v1/V1-11a-perf.json`，长会话样本在 `tempfile.mkdtemp` 内并在 `finally` 删除（L448）。

## 风险与边界

- 在真实服务上创建并删除会话（L186-L197、L294-L317），`measure_first_frame` 可能复用已有会话仅做导航，但首 token 测量必然写入线上目录。
- 预算依赖本机性能与外部浏览器，属环境敏感断言；单次超预算即 failed，无重试或放宽机制。
- `node`、Playwright 通道缺失时不会显式报"环境不可用"，只体现为 3 条 failures 与 failed 状态；服务器起不来的情况单独以"90s 内未就绪"区分（L455-L463）。
