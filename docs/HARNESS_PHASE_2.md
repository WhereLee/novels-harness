# Harness Phase 2：AgentLoop、ToolRegistry、LLM seam

> Phase 2 把 Phase 1 的 session/event 内核接到一个可运行的 turn/step loop 上。
> 仍然是**离线核心**：没有接现有 `/api/sessions/{id}/messages`，也没有 shadow write。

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

- `GenerateRequest`：messages、tools、system、max_tokens、temperature。
- `StreamChunk`：text / tool_call / usage / finish / error。
- `LlmAdapter`：一个 `stream(request)` 协议；`LlmRuntime` 只持有一个 adapter。
- 现有 `novel_harness.llm` 还没有包成 adapter；这是下一步。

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
- step limit → `STEP_LIMIT` 错误。

当前：`12 passed`（Phase 1 + 2 合计），全量后端 `381 passed`，ruff clean。

## 还没做

- 没有把 `novel_harness.llm` 包成 `LlmAdapter`；
- 没有把 `BookTools` 注册成 `ToolDefinition`；
- 没有 shadow write 到现有 session JSONL；
- 没有并行 tool batch / timeout / approval；
- 没有把 AgentLoop 接到 FastAPI/SSE/前端；
- 没有真正的 system-prompt sections/admission（Phase 2 只用单段 system prompt）。

下一步（Phase 2 后半）：

1. `LegacyChatAdapter` 包现有 `ResponsesClient`/`ChatClient`；
2. `BookTools` 逐项注册为 ToolDefinition；
3. 在 `/messages` 的 worker 里同时写新 session（shadow），比较 transcript/tool trace；
4. 通过后再切 API/前端。
