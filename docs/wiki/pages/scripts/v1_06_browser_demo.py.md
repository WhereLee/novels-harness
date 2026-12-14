# scripts/v1_06_browser_demo.py

- sha256: 8a21c7d06eff975b106b92b3e7ec86d40984e7b3ee37fe0161da0bbb1405938e
- category: code
- loc: 216
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

S9 浏览器接线演示：用真实 uvicorn 常驻 harness FastAPI 应用（127.0.0.1:8765），额外挂 `/demo` 内联 HTML+JS 客户端、`/demo/append` 追加事件、`/demo/state` 取快照，供人在浏览器里验证 mux 快照、item patch、缺口修复与重连；所有收发帧写入 `docs/harness-v1/V1-06-browser-trace.jsonl`。运行 `python scripts/v1_06_browser_demo.py`，前台阻塞服务（L211-L212）。

## 关键实现

- 常量（L19-L21）：`PORT=8765`、`SESSION_ID="browser-demo"`、trace 路径为相对路径。
- `build_app`（L140-L208）：构造 `Session(SessionHeader(id=...))` 并追加 `turn/start` 与一条 user/message（L141-L150），注册进 `HarnessSessionService`（L151-L152）；`steps` 计数器与 trace 锁（L153-L154）。
- 启动即清空 trace 文件（L155）；`trace` 回调把 `{ts, direction, frame}` 逐行追加（L157-L164）；以 `create_app(service, trace=trace)` 建应用（L166）。
- `DEMO_HTML`（L29-L137）内嵌客户端：`connect`（L108-L131）连 `ws://<host>/api/remote.mux`，`onopen` 发 `open` 帧，收到 open 帧后记 generation、用快照 projections 初始化、回 `accept`；`item`（L92-L106）对重复 seq 丢弃、对 `seq > lastSeq+1` 记缺口并触发 `repair`；`repair`（L78-L90）GET `/api/harness/sessions/<SESSION>/pages?...afterSeq=` 并校验补页覆盖全部已应用 key；`render`（L56-L76）渲染消息与计数；`window.__dropNext`/`__reconnect` 供手工制造丢帧与重连（L54、L132）。
- 模板替换（L167）：`DEMO_HTML.replace("SESSION", json.dumps(SESSION_ID))`，即 JS 中 4 处 `SESSION` 大写字面量被换成带引号的会话 id。
- `/demo/append`（L173-L202）：role=="user" 追加 `user/message`；否则 `steps` 自增后追加 `assistant/message`（带 turn/step、`source.kind="model"`、空 `stream`），返回 `{"seq": event.seq + 1}`。
- `/demo/state`（L204-L206）：直接返回 `service.snapshot(SESSION_ID)`。
- `main`（L211-L212）：`uvicorn.run(build_app(), host="127.0.0.1", port=8765, log_level="warning")`，无返回值，退出由中断信号决定。

## 依赖与契约

依赖 uvicorn、fastapi/fastapi.responses.HTMLResponse、pydantic.BaseModel 与 `bookfriend.harness.api`（`HarnessSessionService`、`create_app`，其中 `create_app` 的 `trace` 形参在 api/fastapi.py L175-L182 定义）、`bookfriend.harness.session`。读写在相对路径 `docs/harness-v1/V1-06-browser-trace.jsonl`，要求 cwd 为仓库根且该目录已存在（脚本不创建目录）。`uvicorn.run` 传的是 app 实例，不支持 reload/多进程。

## 风险与边界

- 每次 `build_app` 都清空 trace（L155），多实例或与其他写同路径的脚本并行会互相覆盖。
- 会话只存在进程内存，进程退出即丢；相对路径写文件，cwd 不对会在此处抛 FileNotFoundError。
- 端口 8765 与 `v1_11a_ui_gate.py` 默认端口相同，同时运行会端口冲突。
- `/demo/append`、`/demo/state` 无鉴权与输入校验，仅适合本机演示；assistant 分支的 `steps` 自增无并发保护。
