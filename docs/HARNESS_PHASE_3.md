# Harness Phase 3：Projection 读路径与前端 Runtime

> Phase 3 分为两段：3A 先把读模型切到 harness projection；3B 再把写路径、SSE 和旧 API 切到 AgentLoop。当前完成的是 3A。

## 已实现

### 1. Projection API

```text
GET /api/books/{book_id}/harness/sessions   # sessionList projection
GET /api/sessions/{session_id}/projections  # transcript / activeTurn / latestTurn / pendingAsk / sessionList
GET /api/sessions/{session_id}/harness      # 旧 shadow 对照 + diff（诊断用）
```

返回结构：

```text
{
  "session": SessionHeader,
  "seq": 39,
  "book": BookRecord,
  "projections": {
    "transcript": { "messages": [...] },
    "sessionList": {...},
    "activeTurn": {...} | null,
    "latestTurn": {...} | null,
    "pendingAsk": {...} | null
  }
}
```

`transcript.messages` 直接带读者需要的字段：

- `id` / `seq`
- `turn_id`
- `citations`
- `status`
- `process`
- `reasoning`
- `elapsed_ms`
- `timings`
- `protocol`
- `observed_spans`
- `stale_corpus`
- `error`
- `tool_trace`

不再需要前端从 `turns` 重新拼一份 messages。

### 2. 旧会话回填

`_ensure_harness_session()` 在第一次读取旧会话时，把 turn-level JSONL 一次性导入：

```text
data/library/<book>/sessions/<session>.harness.jsonl
```

- 空会话也会生成 header-only 文件，保证 session id 稳定；
- 旧 turn 没有 `turn_id` 时生成稳定的 `legacy-N`，不再静默丢 turn；
- 已存在的 harness 文件不会覆盖；
- 回填使用 `_harness_lock`，并发读只会写一次。

读路径使用 `load_session_readonly()`：只读已提交前缀，不触发 crash repair。这样 projection 读取不会把正在运行的 shadow 会话提前写成 interrupted。

### 3. 事件与投影

- `ShadowTurn.attempt()` 每隔 snapshot 写一条 `assistant/attempt`：只用于 `activeTurn`，不进入 surface transcript。
- `assistant/attempt` 带 `last_event_seq`，刷新后仍能用旧 SSE `Last-Event-ID` 续传。
- `user/message` 现在带 `turn_id`。
- `assistant/message` 现在带 `observed_spans`、`error`、`corpus_fingerprint` 等读者字段。
- `PendingAskProjection`：`turn/start` 清空，`assistant/message.ask` 设置。
- `SessionListProjection` 输出 `pending_ask`、`active_question`、`active_started_at`。
- `latestTurn` 把 `turn/end` 的 `aborted` 映射为 `cancelled`，completed 保留 `ok` / `ask`。

### 4. 前端 Runtime

新增：

```text
web-next/src/runtime/
  sessionStore.ts        # projection -> transcript + active + ask + flags
  sessionStore.test.ts
  useSessionRuntime.ts   # transport + reconnect + cancel + attach
```

`BookPage` 不再持有 `messages` state：

- 初始 transcript 来自 `/projections`；
- 发送时只把 active turn 放进 store；
- SSE delta/status/process 直接进 store；
- terminal 事件把结果落成 transcript message；
- `onSettled` 只做 draft 清理和 query invalidation；
- `useTurnStream.ts` 已删除。

`SessionSidebar` 也改为读 `HarnessSessionRow`（projection sessionList），不再读旧 `SessionMeta`。

## 真实浏览器验证

用真实后端 + 真实模型跑了一次完整回合并重载：

```text
问题：这本书第一章的标题是什么？只回答标题。
回答：第01章 风雪惊变
```

验证点：

- 发送后立即出现用户消息；
- 流式状态行出现；
- 完成后 `.status-line` 消失，回答进入 transcript；
- `/projections` 中 `answered_count=1`、`status=ok`、`activeTurn=null`；
- 刷新后问题和回答仍在，且只有一份。

Playwright：17 passed（真实浏览器，使用当前 `web-next/dist`）。

## 测试与静态检查

- 后端：390 passed
- Harness 子集：21 passed（session / agent / adapter / book_tools / shadow）
- 前端单测：11 passed
- Playwright：17 passed
- ruff clean
- eslint clean
- `tsc --noEmit` + `vite build` clean

## 还没做（3B）

写路径仍然是旧的 `BookFriendAgent` + 旧 SSE：

- `POST /api/sessions/{id}/messages` 仍由旧 turn worker 处理；
- 新 harness 文件是 shadow / backfill，不是唯一事实来源；
- SSE 仍是旧 `status/delta/process/done` 帧，不是 projection patch；
- 还没有 `POST /api/sessions/{id}/prompts`；
- `AgentLoop` 还没有承担真实回答；
- 旧 `bookfriend/session.py` 和旧 `turn_snapshot` 仍在写；
- compaction 仍只作为 log-only `compaction/summary`，transcript 没有做 surface replace；
- 工具调用仍以 `tool_trace` 元数据挂在 assistant message 上，还不是 `tool/call` + `tool/result` surface；
- 多标签页、断线重连、SaaS lease 还没验证。

3B 的顺序：

1. 让 `AgentLoop` 在 shadow 模式下跑同一个问题，对比回答/工具/引用；
2. 新增 `/prompts` + harness SSE projection patch；
3. 前端 transport 改读 harness stream；
4. 删除旧 `/messages` 写路径、旧 `TurnRuntime`、旧 `turn_snapshot`；
5. 删除 shadow 双写，harness 日志成为唯一事实来源。
