# Harness Phase 2：AgentLoop、ToolRegistry、LLM seam

> Phase 2 把 Phase 1 的 session/event 内核接到一个可运行的 turn/step loop 上。
> shadow write、projection API 和前端 runtime 的进展见 [HARNESS_PHASE_3](HARNESS_PHASE_3.md)；
> 写路径仍然由旧 `/api/sessions/{id}/messages` 承担。

## 已实现

```text
src/bookfriend/harness/
  tools.py    ToolDefinition / ToolRegistry / ToolPipeline / ToolResult
  llm.py      GenerateRequest / StreamChunk / LlmAdapter / LlmRuntime
  agent.py    Inbox / AgentLoop（turn/step、tool call、cancel、max steps）
```

### Tools

- `ToolDefinition`：name、description、JSON-Schema 参数、execute、可选 output_schema/timeout/concurrency 元数据。
- `ToolRegistry`：Phase 2 是 scope-free registry；preset/scope 留给后续。
- `ToolPipeline`：
  - lookup unknown tool → `UNKNOWN_TOOL`；
  - 必需参数/类型/枚举校验 → `INVALID_ARGS`；
  - 取消 → `ABORTED`；
  - 工具异常 → `TOOL_ERROR`；
  - 输出不可 JSON 序列化 → `INVALID_TOOL_OUTPUT`。
- 结果统一成 `ToolResult`，直接映射为 `tool/result` surface event。

### LLM seam

- `GenerateRequest`：messages、tools、system、max_tokens、temperature、cancel_check。
- `StreamChunk`：text / tool_call / usage / finish / error。
- `LlmAdapter`：一个 `stream(request)` 协议；`LlmRuntime` 只持有一个 adapter。
- `LegacyChatAdapter` 已包住现有 `novel_harness.llm` client：保留旧客户端的协议/重试/熔断/tool-call 解析，把响应归一成 harness chunks。当前文本是调用后回放，旧 SSE 仍是实时路径；Phase 3 再把它变成真正逐 delta 的 adapter。
- `register_book_tools()` 把现有 `BOOK_TOOL_SCHEMAS` 逐项注册成 `ToolDefinition`，execute 仍委托 `BookTools.execute`。

### AgentLoop

- `Inbox`：`next_turn` 与 `next_step` 两条队列；`followup` / `steer` / claim。
- `run()`：逐 turn 执行，直到 inbox 空或取消。
- 每个 turn：
  - `turn/start`
  - 首次写 `system/message`
  - 写 `user/message`
  - 每个 step：`step/start` → LLM stream → `assistant/message` → `tool/call` / `tool/result` → `step/end`
  - `turn/end`（completed / aborted / error / max-tokens）
- 取消：在 turn/step/tool 之间检查；已启动的 tool 结果仍会写入（不假装没发生）。
- step 上限：`STEP_LIMIT` 错误收尾。
- 工具调用会强制继续下一步，让模型消费 tool result；没有 tool call 才结束。

## 测试

`tests/test_harness_agent.py` 覆盖：

- 两步 loop：text + tool_call → tool result → final answer；
- 无效参数 → `INVALID_ARGS` 回到模型；
- run 前取消不打开 turn；
- tool 执行中取消 → `aborted` 收尾；
- step limit → `STEP_LIMIT` 错误；
- adapter 异常 → error + assistant/attempt。

`tests/test_harness_adapter.py` 覆盖 LegacyChatAdapter 的 text/tool/usage/finish 和异常归一化。
`tests/test_harness_book_tools.py` 覆盖 BookTools → ToolRegistry → pipeline。
`tests/test_harness_shadow.py` 覆盖 shadow turn 写入、幂等、error 收尾。

当前：`18 passed`（Phase 1 + 2 合计），全量后端 `387 passed`，ruff clean。

## Shadow write

`server.py` 在现有 `/api/sessions/{id}/messages` worker 里并行写一份：

```text
data/books/<book>/sessions/<session>.harness.jsonl
```

- 不改变旧回答/SSE/旧 JSONL；
- `turn_start` 时写新日志的 `turn/start` + `user/message`；
- 完成/取消/异常时写 `assistant/message` + `turn/end`；
- 写失败只记录日志，不影响用户请求；
- 删除 session 时一并删除 `.harness.jsonl`；
- 现有 `test_server.py` 已断言 shadow 文件内容和删除行为；
- 新增只读接口 `GET /api/sessions/{id}/harness`：返回 shadow 的 projection + 与旧 transcript 的 `diff`；
- 新增 CLI：`python -m bookfriend.harness.cli diff <legacy.jsonl> <shadow.jsonl>`。

`diff` 只比较 user/assistant 文本；system prompt、tool result、source metadata 留到 projection 阶段比较。

## 还没做

- 没有把 `BookTools` 的 timeout/approval/parallel batch 接进来；
- 没有把 AgentLoop 接到 FastAPI/SSE/前端；
- 没有自动触发 shadow diff（目前可通过 `/harness`、`/projections` 或 CLI 手动查看）；
- 没有真正的 system-prompt sections/admission（Phase 2 只用单段 system prompt）。

下一步（Phase 2 收尾）：

1. 把 AgentLoop 的 `on_delta` 接到现有 SSE 做双跑；
2. 用 `/harness` 的 diff 做一轮真实会话对照；
3. 通过后再切 API/前端。
