# AI Reliability Iterations

Status: P0 implemented; P1 pending  
Created: 2026-12-10  
Related: `docs/ENGINEERING_ROADMAP.md`

> Historical note (2026-12-11): the “边查边说” narration feature described in
> this log was removed. The sections below record what was built and measured at
> the time; they are not current behavior. See `README.md` for the current turn
> and process behavior.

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

## P1 — circuit breaker, fallback, metrics

### Circuit breaker

- `novel_harness.llm._CircuitBreaker`: per primary provider/model, thread-safe.
- Default: open after 3 consecutive failures; cooldown 60s.
- Env:
  - `BOOKFRIEND_CIRCUIT_FAILURES=3`
  - `BOOKFRIEND_CIRCUIT_COOLDOWN_S=60`
- When open, the primary is skipped and the fallback is used immediately. The
  breaker records a half-open probe after cooldown; success closes it, failure
  re-opens it.
- State is in-process and resets on restart. That is intentional for this
  single-user app.

### Cross-provider fallback

- `BOOKFRIEND_FALLBACK_MODEL` (example `deepseek-flash`).
- `make_resilient_client()` wraps the primary protocol client and a second
  provider/model client. It only falls back before any token was emitted, so a
  half-written answer is never spliced with a second model.
- The fallback is best-effort: unknown alias or missing API key leaves the
  primary untouched.
- `last_protocol` / `last_fallback_reason` flow into the done payload and trace.

### Metrics

- `src/bookfriend/metrics.py` keeps a bounded rolling window of turn metrics:
  status, elapsed, TTFT, LLM calls, tool calls, quoted citations, chars,
  prompt/completion tokens, retry count, fallback reason, error kind.
- `GET /api/metrics` returns totals, p50/p95 latency/TTFT, average calls,
  LLM counters, circuit states, and the last 20 turns.
- Counters include primary attempts/failures, fallback attempts/success/failure,
  circuit-open skips, and protocol fallback outcomes.
- `/api/health` now exposes `fallback_model`.

### Evidence

Real cross-provider fallback test:

- Started a second server with `MIMO_BASE_URL` pointing at an unreachable port,
  `MIMO_TIMEOUT=2`, `MIMO_MAX_RETRIES=1`, and
  `BOOKFRIEND_FALLBACK_MODEL=deepseek-flash`.
- First turn: primary timed out twice, protocol fallback failed twice, DeepSeek
  fallback answered `第36章 大军西征` in **9.5s**. Metrics:
  `fallback_turns=1`, `fallback_attempts=2`, `fallback_success=2`,
  `primary_failures=2`, `protocol_fallback_failures=2`.
- Second turn: the breaker had 3 failures and was **open**. It skipped the
  primary (`circuit_open=1`) and answered via fallback in **5.3s**. Metrics:
  `primary_attempts=3`, `fallback_success=4`, circuit state
  `mimo/mimo-v2.6-flash: open`.
- This proves both the breaker and the fallback, not just the happy path.

### Tests added

- `tests/test_resilient_client.py`: primary failure → fallback; emitted error
  does not fallback; open circuit skips primary; cooldown probe; no-alias
  returns primary.
- `tests/test_metrics.py`: totals, percentiles, fallback/error counters.

### Narration setting (latency control)

The reader asked for a switch because between-tools narration adds time.

- `ChatIn.narration: bool = True` (backwards compatible: old clients keep the
  current behavior).
- The new reader exposes “边查边说（旁白）” in the session sidebar, persisted
  in `localStorage` under `bookfriend.narration`.
- When off:
  - the system prompt gets a turn-level “关闭旁白” instruction: no reader-facing
    prose before tools, no “我先查/我读一下/我确认一下”；
  - the worker drops any tool-call prose instead of emitting
    `narration_commit`;
  - the agent does not accumulate narration into the final answer;
  - tool status lines still show (`在找原文`, `在翻第 39 章`) and citations still
    work.
- `/api/metrics` records `narration:on` / `narration:off` per turn.

Evidence:

- API probe with `narration:false`: **0 narration commits**, no planning
  preface in the answer, 575 chars, 43.9s on the canonical question (model
  variance; earlier narrated run was 74.7s).
- Browser toggle: `localStorage=off` -> answer started directly with the
  judgment; `localStorage=on` -> quote turn showed
  “我直接读铁枪庙那一段。” before the quote.
- Setting persisted across reload.

### Remaining P1

- A fake-provider fault suite for 429/500/half-stream/malformed SSE should be
  committed to CI rather than run ad hoc.
- Replace the in-process metrics window with a small persistent dashboard if
  the product needs history across restarts.
- Provider-level cancel still cannot close a completely silent socket; it
  checks on the next line/stream timeout.
- Fallback capability parity (tool calling, context window, cost) needs a
  policy rather than “whatever alias is configured”.

## P0 follow-up — citation, stance, quote reads

These were found by the reader after the P1 pass.

### Citation punctuation mismatch

A real quoted line could stay `search` instead of `quoted` when the model
changed the final `，` to `。`. The reader then saw “本轮未引用原句” next to a
real quote.

- `normalize_quote_loose()` ignores punctuation for containment checks.
- `mark_quoted()`, read-line localization, `_unverified_quotes()`, and
  `_quote_is_observed()` all fall back to loose matching.
- The citation drawer’s mismatch check ignores punctuation too.
- Test: `test_mark_quoted_tolerates_terminal_punctuation`.
- Browser: quote answer now shows `引用 1 处`; drawer opens the quoted line
  (第40章 第267行) with no contradiction note.

### Cross-turn stance drift

An exact repeated question could silently switch from 李萍 to 洪七公.

- For an exact repeated question, the server passes the latest `ok` answer as
  `prior_stance`.
- Follow-ups that start with 继续/接着/那/为什么/etc. or explicit continuation
  words also inherit the previous answer as a stance ledger.
- The agent adds `[立场连续性]` and requires “我改选…，因为…” when changing.
- Trace: `question_start.prior_stance=true`.
- Probe: 李萍 → “继续” → “为什么不是洪七公？” all kept 李萍; the second opened
  “不是洪七公，理由很简单…”.

### Quote-mode read wandering

The model could read four ranges around a search hit and still miss it.

- The first read that misses a search hit is redirected to the hit window
  (`read_hint_override`).
- Once a chapter’s hit line has been read, later explicit ranges are allowed;
  this avoids forcing the same window repeatedly.
- Explicit “开头/章首/第一次” reads stay exempt.
- Probe: quote question 60.3s / 6 tool calls before; 26.9s / 5 tool calls
  after, with the same correct quoted citation. Tool trace shows one override
  per chapter, then the model’s requested ranges.

### Provider cancel

- `cancel_check` is threaded through Responses/Chat/Fallback/Resilient clients
  and checked before each attempt and each streamed line.
- A daemon watchdog closes the HTTP response when cancel is observed, so a
  completely silent stream no longer waits for the read timeout.
- Unit tests: partial-delta cancel (`emitted=True`), silent-socket cancel
  (`emitted=False`, returns in <1s).
- Remaining: non-stream calls still rely on the request timeout.

### Tests

- Full backend suite: 369 passed.
- `ruff check src/bookfriend src/novel_harness tests`: clean.
- Frontend `npm run lint`, `npm test`, `npm run build`: clean.
- Playwright `npm run test:e2e`: 18 passed (Chrome channel, real backend plus
  deterministic SSE routes and a resumed truncated stream).

## Turn lifecycle and refresh recovery (2026-12-11)

The reader-refresh defect came from a split lifecycle: a live `TurnRuntime`
existed only in memory, while the session JSONL received a turn only after it
finished. Later SSE-resume work fixed transport reconnects for the same page,
but not a new page, because the `turn_id` lived only in a React ref.

The fix follows the event-sourced direction used by dsh:

- `turn_start` (question, turn id, narration flag) is appended before the
  worker starts.
- `turn_snapshot` (visible text, narration, process, cursor) is appended every
  `BOOKFRIEND_TURN_SNAPSHOT_INTERVAL_S` (default 0.75s).
- the final `turn` closes the open turn; existing readers are unchanged.
- `GET /api/sessions/{id}` exposes `active_turn`; the frontend renders the
  original question/draft and attaches to
  `GET /turns/{id}/stream?Last-Event-ID=snapshot`.
- startup/lazy recovery closes orphaned turns as `interrupted` with the partial
  draft, and the UI shows a retry rather than silently dropping the question.
- A second tab can attach to the same runtime; disconnecting a tab does not
  cancel work.

Evidence:

- Real browser refresh during the canonical turn kept the question, narration,
  and `在翻书 · 3 秒`, then continued streaming.
- Real server kill during a turn: after restart the turn was `interrupted`, the
  question and retry were shown, no console error.
- Backend `369 passed`; Playwright `18 passed`, including the deterministic
  active-turn attach test.
- Design/reference note: `docs/TURN_STATE_PERSISTENCE.md`.

## Reader-facing quality pass

- **First appearance:** questions containing 第一次出场/初登场/首次出现/最早
  提到 get a turn-level search+read requirement. If the model answers from
  `book_memory` without reading, the agent retries once. Probe: 黄蓉 first
  appearance → 第07章 比武招亲, quoted line 143, 25.3s.
- **Stale corpus:** old turns with a different fingerprint show
  “这条回答基于旧正文，替换后仅作历史保留。”; their citation button is hidden
  so rewritten line numbers cannot be opened. Verified with a disposable book
  through the real replace API.
- **Session list:** titles stuck on “新对话” are backfilled from the first
  question without touching `updated_at`; each row has a confirmed delete
  action. Deleting the active session returns to the book.
- **Claim checker:** wired behind `BOOKFRIEND_CLAIM_CHECK=off` (default). On
  adds one judge call per extracted claim (max 8); off keeps latency low.
- **Cross-turn stance:** exact repeats and explicit follow-ups inherit the
  previous answer as a stance ledger; a change requires “我改选…，因为…”.
- **Quote read cost:** quote-mode read hints redirect only the first miss per
  chapter; after the hit line is read, later requested ranges are allowed.
  60.3s/6 tools → 26.9s/5 tools with the same correct citation.

## Next

1. Visual snapshot baselines for chat states and 100+ session rendering
   performance.
2. Durable queue / auto-resume for continuing work after a server restart (dsh
   keeps this optional; this product currently retries explicitly).
3. Faster tool-planning model or shorter planning prompts for 60–90s
   comparison turns.
4. Rebuild/backfill `book_map` first-appearance data (behavior is guarded, data
   is still sampled).
5. A per-turn “严格核对” switch instead of the env-only claim check.
6. Non-stream request cancel that can close a silent socket immediately.
