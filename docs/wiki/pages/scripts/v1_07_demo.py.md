# scripts/v1_07_demo.py

- sha256: fd6640251bb8f24e14587e4f71282cb35fda25f66fcfd7355a88ba3d4d446757
- category: code
- loc: 332
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

V1-07 浏览器接线演示服务：在 V1-06 mux 之上提供 web-next projection 运行时所需的 HTTP 面，内置一个确定性"玩具回合"（不含真实模型），并可选托管 `web-next/dist` 静态站点。用于人工在浏览器验证投影消费、流式草稿到 durable 消息的切换、乐观输入对账与断线重连基线替换。运行方式为常驻 uvicorn 服务，无自动产物。

## 关键实现

- 日志落盘（L32-L49）：`_append_line` 在 `_trace_lock` 内追加一行 JSON；`_trace` 写 `docs/harness-v1/V1-07-browser-trace.jsonl`（mux 帧），`_event` 写 `V1-07-server-events.jsonl`（submit/cancel/error 业务事件）。
- `DemoEngine.submit`（L63-L103）：持锁拒绝并发（运行中返回 None），自增 turn 后依次 append `turn/start`、`step/start`、`user/message`（带 `client_message_id`），append 异常时尽力 `_finish(error)` 后再抛出；随后起 daemon 线程执行 `_run_turn`。
- `_run_turn`（L130-L186）：用固定中文答句切成 3 段（L137），每段前 `self._cancel.wait(0.18)`，被取消即以 `aborted/cancelled` 结束，否则逐次 append 累计文本的 `assistant/attempt`，最后 append `assistant/message`、`step/end`、`turn/end completed`；异常记 `_event("error")` 并转 `kind=error`。
- `_finish`（L117-L128）：仅在运行中生效；若已请求取消而原因为 `completed`，改写为 `{"kind":"aborted","reason":{"kind":"cancelled"}}`，`finally` 复位 `_running`。
- `seed_session`（L189-L232）：构造 `Session(id="browser-07", metadata.title="光合作用与能量流")` 并预置一轮完整问答（`turn/start`+`user/message`+`assistant/message`+`turn/end`）。
- `build_app`（L240-L315）：先清空两个 jsonl（L241-L242），`HarnessSessionService` 注册种子会话，`create_app(service, trace=_trace)` 挂载 mux；再补 `POST .../messages`（非本会话 404、空文本 400、忙 409）、`POST .../cancel`、`GET .../demo-state`（返回 running/seq/sessionId）。存在 `web-next/dist/index.html` 时挂 `/assets` 静态目录与 SPA 兜底路由，兜底前用 `candidate.is_relative_to(dist_root)` 阻止路径穿越（L302-L307）；否则打印构建提示。
- `main`（L318-L328）：`--host`（默认 127.0.0.1）、`--port`（默认 8000），阻塞式 `uvicorn.run`，无返回值与退出码语义。

## 依赖与契约

依赖 fastapi（`FastAPI/HTTPException/StaticFiles/FileResponse/JSONResponse`、pydantic `BaseModel`）、uvicorn，以及 `bookfriend.harness.api.{HarnessSessionService}`、`bookfriend.harness.api.fastapi.create_app`、`bookfriend.harness.session.{Session,SessionHeader}`（L13-L21）。读写：追加写两个 `docs/harness-v1/V1-07-*.jsonl`（每次 `build_app` 先截断），只读 `web-next/dist`。注意本文件未自行插入 `sys.path`，运行时需 `bookfriend` 已在导入路径中（`pyproject.toml` 的 `pythonpath=["src"]` 只对 pytest 生效）。

## 风险与边界

- 演示回答为固定字符串且显式声明"不来自真实模型"（L131-L136），不能作为模型链路证据。
- 全局单例状态：固定会话 `browser-07`、进程内单个 `DemoEngine`，多浏览器同时操作会互相争用 409 与取消状态；无多会话隔离。
- 每次启动都会清空 trace/event 文件（L241-L242），并发或多实例运行会互相覆盖证据。
- SPA 兜底只判断 `dist/index.html` 是否存在（L291），前端产物不完整时仍会启动并返回缺资源页面。
