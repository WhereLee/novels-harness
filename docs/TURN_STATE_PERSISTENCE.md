# Turn Lifecycle and Refresh Recovery

Status: implemented 2026-12-11  
Related: `docs/AI_RELIABILITY_ITERATIONS.md`,
`docs/FRONTEND_REWRITE_BRIEF.md`

> Later on 2026-12-11 the “边查边说” (between-tools narration) feature was
> removed at the product's request. `turn_start` no longer stores a narration
> flag, and snapshots expose only the reader-visible answer draft. The rest of
> this document is unchanged.

## The failure this fixes

A reader sends a question, the model is still generating, and they refresh the
page. Before this pass the question disappeared because:

- `TurnRuntime` (the live SSE event log) was in memory only;
- the question was written to the session JSONL only after the turn finished;
- `GET /api/sessions/{id}` returned only finished turns;
- `useTurnStream` kept the `turn_id` and cursor in a React ref, which refresh
  destroys;
- there was no server endpoint that let a new client discover the active turn.

The old SSE resume endpoint was real, but it required a `turn_id` that only the
old page knew. That is a transport reconnect, not conversation recovery.

## What mature systems do

The direction is not “bridge an ephemeral stream to a durable session”. It is
“make the in-flight turn part of the session state from the start.”

### DeepSeek Harness (local source)

`dsh` is event-sourced:

- `packages/core/agent-loop/src/agent.ts:324` appends `turn/start` before the
  model call; `agent.ts:449/453` appends the user prompt as `user/message`.
- `packages/core/session/src/types.ts` defines one append-only SessionEvent
  vocabulary (`turn/start`, `user/message`, `assistant/message`,
  `assistant/attempt`, `tool/call`, `tool/result`, `turn/end`, ...).
- `packages/session/session-query/session-query/README.md:108/117` is live-first:
  the same session id resolves either the live in-process Session or a cold
  persisted log; a reader does not need a client-held turn handle.
- `packages/session/session-turn-outline/README.md:47/65` anchors navigation on
  `turn/start`; the response is a draft while streaming and commits at
  `turn/end`.
- On server restart, `packages/session/session-persistence/README.md:63`
  appends synthetic closers: tool errors, an open `step/end`, and
  `turn/end { interrupted }`.
- `packages/experimental/session-auto-resume` is an **optional** continuation
  layer: it marks running turns, then starts a new continuation turn after a
  restart. It is shipped off by default.

Important distinction: dsh keeps the open turn and prompt durable, but live
assistant chunks are process-local; a hard crash before settlement loses the
partial assistant stream. The default Web profile does **not** auto-continue.
It shows the interrupted turn and the user can retry.

Sources:
- `docs/subsystems/persistence.md:108-112`
- `packages/session/session-data-persisted/README.md:52`
- `packages/session/session-persistence/README.md:157`
- `packages/api/session-controller/src/web/controller.ts:32-77`

### Vercel AI SDK

`useChat({ resume: true })` performs `GET /api/chat/[id]/stream` on mount. The
chat record persists `activeStreamId`; Redis holds the stream; the stop endpoint
is separate from a disconnect. Recovery is keyed by chat id, not by a
turn handle kept in a React ref.

https://ai-sdk.dev/docs/ai-sdk-ui/chatbot-resume-streams

### LangGraph / LangChain

`threadId` is persisted; remounting with the same thread id reattaches to the
in-flight run. `stream.disconnect()` keeps server work alive; `stream.stop()`
cancels it.

https://docs.langchain.com/oss/python/langchain/frontend/join-rejoin

### OpenAI Responses background mode

A background response has a server-owned `response.id`; events carry a
`sequence_number`; reconnecting uses
`GET /responses/{id}?stream=true&starting_after=<seq>`.

https://learn.microsoft.com/en-us/azure/ai-foundry/openai/how-to/responses

Common invariant:

> After a refresh or reconnect, a new client can discover the active work using
> a durable conversation identifier. A turn id and cursor can help, but they are
> not the only source of truth.

## What Book Friend now does

### Durable log records

The session JSONL now carries three records for an active turn:

```json
{"type":"turn_start","turn_id":"...","question":"...",
 "corpus_fingerprint":"...","ts":"..."}
{"type":"turn_snapshot","turn_id":"...","status":"running",
 "status_text":"在翻书","text":"...","reasoning":"...",
 "process":[...],"last_event_seq":42,"elapsed_ms":1200,"ts":"..."}
{"type":"turn","turn_id":"...","question":"...","answer":"...","status":"ok",
 "citations":[...],...}
```

- `turn_start` is written before the worker starts.
- `turn_snapshot` is written by a per-turn snapshotter every
  `BOOKFRIEND_TURN_SNAPSHOT_INTERVAL_S` (default 750ms) while the runtime has new
  events. It preserves the reader-visible draft across a page reload or a hard
  restart.
- The final `type:"turn"` record closes the turn. `SessionStore.turns()` still
  returns only final turns, so every existing consumer remains compatible.
- `SessionStore.active_turn()` folds the latest open start + snapshot;
  `pending_turn_starts()` drives crash repair.

### Session API

`GET /api/sessions/{id}` now returns:

```json
{
  "session": {"active_turn_id": "...", "active_status": "running", ...},
  "turns": [...final turns...],
  "active_turn": {
    "turn_id": "...",
    "question": "...",
    "status": "running|interrupted",
    "status_text": "在翻书",
    "text": "已生成的正文",
    "process": [...],
    "last_event_seq": 42,
    "elapsed_ms": 1200,
    "started_at": "..."
  }
}
```

The frontend uses `active_turn` to render the question and a pending assistant
message, then calls the existing
`GET /api/sessions/{id}/turns/{turn_id}/stream` with `Last-Event-ID` set to the
snapshot cursor. It does not need a client-stored turn id.

### Refresh and multi-tab

`BookPage` on mount:

1. loads the session detail;
2. renders finished turns;
3. if `active_turn.status === "running"`, seeds the live stream with the
   snapshot text and resumes from the snapshot seq;
4. if `active_turn.status === "interrupted"`, renders the question and partial
   answer, shows “上一轮在服务重启时中断，可以重试”, and offers retry.

A second tab does the same against the same in-process `TurnRuntime`; each tab
has its own SSE reader, but the server event log is shared. Closing a tab does
not cancel work. `sessionStorage`/`localStorage` is not the source of truth for
turn discovery.

### Crash recovery

On startup, `_recover_interrupted_turns()` scans sessions and appends a final
`status:"interrupted"` turn for every open `turn_start` whose runtime no longer
exists. The partial snapshot is preserved, the title is backfilled if needed,
and the active meta fields are cleared. `GET /api/sessions/{id}` is self-healing
too (lazy recovery) so tests and single-process restarts do not depend on
startup timing.

This mirrors dsh's “open turn + synthetic closer” behavior. Auto-continue is
not enabled; the reader gets an explicit retry instead of silent re-execution.

### What is durable / what is not

| State | Durable? |
|---|---|
| Question, turn id, turn started | yes, `turn_start` |
| Reader-visible draft, process, cursor | yes, snapshots at the configured interval |
| Exact SSE token sequence / Last-Event-ID replay after hard crash | no; live runtime only |
| Final answer, citations, usage, tool trace | yes, final turn record |
| Server restart continuation of the original model call | no; turn is marked interrupted |
| Full event log / queue / multi-process execution | not implemented; this remains a local single-process product |

The snapshot interval is the durability/cost tradeoff. A hard crash can lose at
most the last interval of draft text, but the question and an interrupted turn
remain. Exact token replay across a hard crash would require a durable event log
or an external stream buffer (the Vercel/OpenAI pattern); that is a separate
queue/storage project.

## Acceptance evidence

- Backend: `369 passed`; `ruff` clean.
- Frontend: lint, Vitest 6, build clean.
- Playwright: `17 passed`, including
  `active turn snapshot reattaches after reload` (seed text + resumed delta +
  final answer, no duplicate question).
- Real browser refresh: canonical question, reload during generation; question,
  draft text and `在翻书 · 3 秒` remained, then the stream continued.
- Real crash: killed the server during a turn; after restart the session showed
  `interrupted`, the original question, a visible retry banner, and no console
  error. The session was deleted after the probe.
- Old sessions with only final `turn` records need no migration; `active_turn`
  is null and `turns()` is unchanged.

## Known limits

- `turn_snapshot` repeats the full visible draft; long turns grow the JSONL.
  The interval is configurable; a future version can store compact delta runs
  instead.
- One active turn per session; a second concurrent question gets 409. dsh uses
  a durable inbox/queue; that is a larger change.
- Auto-continue after a server restart is intentionally not enabled. It is an
  explicit retry in this product.
- Single-process local deployment only; there is no cross-process writer lease
  or durable worker. The old `TurnRuntime` cap still applies to live runtimes.
- A prompt sent before the server accepts the request is still client-local;
  after acceptance `turn_start` is durable.
