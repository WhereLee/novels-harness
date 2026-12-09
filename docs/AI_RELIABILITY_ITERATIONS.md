# AI Reliability Iterations

Status: P0 implemented; P1 pending  
Created: 2026-12-10  
Related: `docs/ENGINEERING_ROADMAP.md`

## Scope

This pass made the AI turn survive the failures that matter most to a reader:

- a dropped browser connection;
- a duplicated submit after a timeout;
- a provider that never returns;
- a turn that exceeds its budget;
- an explicit stop.

It does not yet add a circuit breaker, a second provider, a metrics dashboard, or
a durable job queue. Those are P1/P2.

## What changed

### Per-turn event log and resume

- `src/bookfriend/turns.py`: `TurnEvent` + `TurnRuntime`. Each turn has a
  thread-safe, append-only event log with sequence numbers and a terminal event.
- SSE frames now carry `id: <seq>`.
- `GET /api/sessions/{session_id}/turns/{turn_id}/stream` attaches to a running
  turn and replays events after `Last-Event-ID`.
- A client disconnect no longer sets the cancel flag. The worker continues and
  the event log is retained; a reconnect resumes from the last event.
- A closed turn returns a single terminal event instead of replaying hundreds of
  old deltas.

### Turn idempotency

- `ChatIn.turn_id`; `QuestionResult.turn_id`; session JSONL persists it.
- `SessionStore.turn_by_id()` finds a completed turn.
- `POST /messages` with an existing `turn_id`:
  - attaches to the running turn;
  - returns the stored terminal event if the turn is already complete;
  - rejects a different question or a different session with 409.
- After a server restart, a completed turn is still found in JSONL and returns
  the same answer in one `done` event.

### Budgets and deadlines

- `novel_harness.llm` now accepts an absolute `deadline`:
  - request timeout is capped by remaining time;
  - the stream checks the deadline on every line;
  - retries use exponential backoff with full jitter and never sleep past the
    deadline;
  - `LLMError.kind` distinguishes timeout / rate_limit / unavailable / network /
    invalid_response / deadline.
- Agent calls pass `started + BOOKFRIEND_TIME_BUDGET_S`; forced final answers
  get `BOOKFRIEND_FINAL_GRACE_S` extra seconds.
- A deadline during a normal step sets `force_next`, so the agent tries a final
  answer instead of hanging or dumping an exception.
- If the forced answer also misses its grace deadline, the turn ends as a
  controlled failure instead of blocking the worker.

### Faster cancel

- `/cancel` sets the runtime cancel flag and waits at most 2 seconds, down from
  8.
- The reader UI freezes the live turn immediately (measured 21 ms), then the
  worker settles in the background.
- A cancelled turn keeps its between-tools narration and is persisted with its
  `turn_id`.

### Reader-facing recovery

- Error payloads carry `kind`; the reader maps it to specific copy
  (deadline / rate limit / timeout / network / unavailable / content filter /
  tool error).
- The cancelled message no longer repeats “已停止” three times; it shows the
  narration + `（已停止，未完成）` and one “这轮停在这里，要继续吗？” action.

## Evidence

### Disconnect + resume (Python SSE probe)

- Created a turn with `turn_id`.
- Read 8 events, closed the connection.
- Resumed with `Last-Event-ID: 8`.
- Received events 9–763 and a final `done`.
- Total 52.4 s; one stored turn; answer complete.

### Disconnect + resume (real browser)

- Injected a fetch wrapper that truncated the first POST stream after 8 SSE
  events.
- The page automatically issued
  `GET /api/sessions/16ec11742ea9/turns/ff85ff43-.../stream`
  with `Last-Event-ID`.
- The resume GET was `200` and lasted 37.4 s; the final message was complete,
  no duplicate user bubble, no console errors, one persisted turn.
- Final: 39.2 s, 3 LLM, 3 tools, 652 chars, 5 quoted citations.

### Duplicate submit after restart

- Restarted the server, then posted the same `turn_id` and question to the
  completed session.
- Response: one `done` event in **39 ms**, same answer.
- Session lookup: exactly one turn with that `turn_id`.

### Total deadline

- Fake SSE provider that trickles one token every 250 ms.
- `deadline = now + 1s` raised `LLMError(kind="deadline", emitted=True)` after
  **1.03 s**, not after the 10 s stream timeout.
- Separate budget probe with `BOOKFRIEND_TIME_BUDGET_S=1` and
  `BOOKFRIEND_FINAL_GRACE_S=5`: the turn produced a clearly marked `（未核）`
  answer in **5.3 s**, with no hang.

### Cancel

- Browser stop while the first narration was visible: pending row gone in
  **21 ms**.
- Persisted answer:
  `我先读一下第38章李萍那一段。\n\n（已停止，未完成）`.
- No console errors.

### Canonical smoke after all reliability changes

- 30.1 s, 3 LLM calls, 3 tools, 737 chars, 3 quoted citations.
- Two narration segments preserved; no quote retry; no console errors.
- `turn_id` persisted in the session JSONL.

## Tests added

- `tests/test_turns.py`: event sequencing, cursor replay, terminal idempotency,
  waiter wake-up.
- `tests/test_llm_deadline.py`: expired deadline, timeout cap, jitter bounds,
  error kind.
- `tests/test_session.py`: `turn_id` roundtrip and `turn_by_id`.

These are safety-net tests, not product acceptance; the browser/SSE evidence
above is the acceptance path.

## Remaining risks

- A provider that is completely silent after the last token still only unblocks
  on the stream idle timeout or cancel check; there is no forced socket close
  yet.
- A server restart loses the in-flight worker. The frontend recovers by seeing
  `404` on resume, clearing the partial draft, and re-posting with the same
  `turn_id` (observed in the server log), but the old partial answer is lost.
- Event logs keep every reasoning/delta event. Retention is bounded by
  `BOOKFRIEND_TURN_RUNTIMES` (default 128), but a single very long turn can be
  large.
- There is no circuit breaker, second provider/model fallback, SLO dashboard,
  or fake-provider CI fault suite yet.
- `LLMError.kind` is best-effort; local tool exceptions are not yet classified.

## Next

1. Circuit breaker + second model/provider fallback.
2. Structured metrics: TTFT, total, retries, fallback, tokens, cost.
3. Fake provider fault suite (timeout, 429, 500, half stream, malformed SSE).
4. Provider-level cancel that can close a silent HTTP connection.
5. Durable turn state across server restarts, if the product needs it.
