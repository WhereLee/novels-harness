# scripts/v1_10b_browser.py

- sha256: 7e5458b215a8aa81208856dafda1169c4e372d6ee128b2594b640e8f2e8237ac
- category: code
- loc: 283
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

V1-10b 切换验证脚本，模拟 web-next 的调用方式（HTTP 控制面 + WebSocket mux）驱动生产应用，记录 journal/usage/trace 证据到 `docs/harness-v1/V1-10b-browser.json` 与 `V1-10b-trace.jsonl`。`--serve` 模式只把生产应用常驻起来，供后续浏览器门禁点击同一构建。

## 关键实现

- 入口参数（L220-L227）：`--serve` 与 `--port`（默认 8767）；`--serve` 调用 `serve`（L212-L217）以 uvicorn 在 `127.0.0.1` 常驻，随后返回 0。
- 非 live 分支（L228-L250）：`RUN_LIVE_LLM != 1` 时，若已有产物 `status == "passed"` 则打印"保留既有通过产物"并返回 0；否则写 `status: "skipped"`、`reason: "RUN_LIVE_LLM!=1"` 并返回 0。即无 LLM 环境下不产生失败。
- 服务拉起（L252-L265）：构造 `uvicorn.Server` 放入 daemon 线程，轮询 `server.started` 最多 30 秒，未启动则 `SystemExit`；`finally` 中置 `should_exit` 并 `join(timeout=10)`（L268-L270）。
- `run_flow`（L53-L209）：httpx 客户端先取 `/api/health`、`/api/books`（无书即 `SystemExit`，L63-L64），用首本书建会话（L66-L67）；连接 `ws://127.0.0.1:{port}/api/remote.mux`，发 `open` 帧（streamId=`browser`）并校验回包类型，取 `generation` 与快照中的 `transcript`/`sessionList` 投影（L85-L89），再发 `accept` 帧后 POST 首条消息（L100-L104）。
- 收帧循环（L105-L138）：`recv(timeout=2)` 超时继续，直到 `TIMEOUT_S`（环境变量 `BROWSER_TIMEOUT_S`，默认 300，L33）到期；`end` 帧置 `status="ended"` 退出，`item` 帧的 patches 更新 transcript/sessionList，并按 `sessionList.status ∈ _TERMINAL` 且 `active_turn==0` 收尾（L135-L138）。
- 判定（L139-L162）：从 journal 末条取 `answer_excerpt`/`status`/`citations`/`tool_names`，checks 含 `muxOpened/submitted/turnFinished/sessionListStatus/answered/journalStatusOk/citationsAttached/toolsUsed/frames`；passed 只要求前五项中的 `turnFinished`、列表状态终态、`answered`、`journalStatusOk`、`citationsAttached` 全为真，`toolsUsed` 与帧数仅记录不参与判定。
- 产物（L163-L203）：`status` 取 `passed`/`open`，含 provenance、question 的 sha256 前 16 位、transcript 统计（消息数、答案字符数、引用数）、sessionRow、journal 摘要与 trace 字节数；`finally` 中 DELETE 会话并关闭客户端，异常被吞掉（L204-L209）。退出码仅在 `status == "passed"` 时为 0（L279）。

## 依赖与契约

需要 httpx、websockets.sync.client、uvicorn 与 `bookfriend.server.app`（L214-L215）；`sys.path` 插入 `<root>/src`（L22-L23）以解析包，`evidence_provenance` 由脚本所在目录 `scripts/` 解析（L25）。环境变量：`BROWSER_QUESTION`（默认郭靖黄蓉问题，L29-L32）、`BROWSER_TIMEOUT_S`、`RUN_LIVE_LLM`。写 `docs/harness-v1/V1-10b-browser.json` 与 `V1-10b-trace.jsonl`（trace 在每次运行开始时被清空，L59）。

## 风险与边界

- 对真实服务有写操作：会创建 harness 会话并在 finally 中删除该会话（L206），指向非临时实例时等于改动线上会话数据。
- 判定可"放行"：`status:"open"` 也算一次成功执行，只在 `main` 以退出码 1 表达（L279）；不设 `RUN_LIVE_LLM=1` 时整体跳过，也不会验证任何链路。
- 读取 `books[0]` 与 journal 末条（L65、L142）依赖数据/接口顺序；`/api/sessions/{id}/journal` 若返回空 entries，`entry` 退化为 `{}` 并使 answered 判假，不会报错中断。
- trace 以追加方式写入但先被清空（L40-L41、L59），并发运行会互相覆盖同一路径。
