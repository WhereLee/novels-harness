# scripts/v1_08b_demo.py

- sha256: a0953c91a9924431bff2649132eddc3c549da26b3671e89020f50c19a08a06d2
- category: code
- loc: 537
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

V1-08b 消费方演示：把子代理控制面暴露为 HTTP，并用 TestClient 在进程内跑完整场景（列表/steer/queue/interrupt/错误码），产物为 `docs/harness-v1/V1-08b-demo.json`；`--serve` 模式用 uvicorn 在 `--port`（默认 8000）托管同一世界并开启 mux trace，供内置浏览器验证。全部为脚本化 LLM，无网络与凭据。

## 关键实现

- `DemoAdapter`（L108-L154）：按 `session_id` 排队脚本，`Condition` 等待最长 5 秒；根会话无脚本时回退 `notice handled N`，其它会话无脚本即断言失败，避免并行子代理抢占彼此脚本。
- `World`（L162-L231）：装配 `LlmRuntime`+`AgentLoop`+`JsonlSessionPersistence`+`SubagentRuntime` 与 `register_subagent_tools`；创建根会话 `v1-08b-root` 并 `runtime.register(parent)`；`HarnessSessionService(subagent_registry())` 注册父会话，`SubagentControlService` 后 `bind_root`（L182-L185）。
- `_watch_catalog`（L191-L207）：守护线程 60 秒内轮询父会话事件，见到首个 `subagent/catalog` 即认定伪造子代理 id，并为其预置三段脚本：`gate1` 门控的 "initial findings"、steer 后文本、`gate2` 门控的 "resumed answer"（门控超时 180 秒）。
- HTTP 面（L254-L316）：覆盖 `POST .../messages`（每次提交先注入 `subagent` 工具调用与后续文本脚本，再 `followup`）、`POST .../cancel`、`POST /api/demo/gate/{name}`（释放 gate，未知 404）、`GET /api/demo/state`（seq/childId/通知数/存活子代理）；存在 `web-next/dist/index.html` 时挂 `/assets` 与带 `is_relative_to` 守卫的 SPA 兜底（L318-L327）。
- `run_checks`（L332-L507）：按序断言 submit 200、子代理被物化为 `running`、steer 200 后 `subagent/end` 落定且列表转 `inactive/completed`、子会话 transcript 含 steer 文本、queue 触发第二个 `subagent/start` 且列表回到 `running`、interrupt 后 `stopReason=aborted`、通知覆盖 `completed`+`aborted`、子会话快照 `subagentRun.value.stopReason=aborted`。
- 错误码契约（L458-L484）：未知 agent → 404 `AGENT_NAME_NOT_FOUND`；空 message → 400 `INVALID_ARGS`；未知根会话列表 → 404 `NOT_FOUND`，均校验响应体 `error.code`。
- `main`（L510-L533）：每次运行新建 `mkdtemp("v1-08b-demo-")` 工作区；非 `--serve` 直接 `run_checks`；`--serve` 构建带 trace 的 app 并阻塞运行；`finally` 统一 `world.shutdown()`。

## 依赖与契约

依赖 fastapi/pydantic/uvicorn、`bookfriend.harness.api.{HarnessSessionService,SubagentControlService}`、`create_app(service, trace=..., subagents=...)`、`bookfriend.harness.subagent.{SubagentRuntime,register_subagent_tools,subagent_registry}`、`bookfriend.harness.agent|llm|session|tools`（L24-L57）。`sys.path` 插入 `<root>/src`（L22）。写 `V1-08b-demo.json`；serve 模式清空并追加 `V1-08b-trace.jsonl`（L246-L249、L234-L243）；会话数据在临时工作区。`DSH_COMMIT` 仅作常量写入产物（L63、L489）。

## 风险与边界

- 临时工作区 `mkdtemp` 未被删除（L516，无 `rmtree`），重复运行会累积会话文件。
- `_watch_catalog` 依赖"第一个 catalog 事件"和固定 60 秒窗口（L192），并在该线程内为子代理补齐脚本；线程未取到 catalog 时后续断言只能以超时失败呈现。
- 多处 `wait_until` 默认 8 秒（L73-L79、L343、L395-L428），慢机上以 `AssertionError` 中断，产物不落盘。
- 检查列表依赖硬编码的 agent 名 `researcher`、`error.code` 字符串与投影键 `subagentRun`（L352、L454、L463-L483），命名变更后需同步修改。
