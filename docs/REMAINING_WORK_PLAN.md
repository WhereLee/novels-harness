# Remaining Work Plan

Status: active  
Created: 2026-12-10  
Related: `docs/ENGINEERING_ROADMAP.md`, `docs/AI_RELIABILITY_ITERATIONS.md`,
`docs/FRONTEND_REWRITE_BRIEF.md`

This is the working plan after the P0/P1 reliability pass and the first reader
frontend rewrite. Items are ordered by reader-visible trust, then reliability,
then craft and data.

## P0 — reader trust and correctness

### 1. Citation punctuation mismatch

Symptom: an answer quoted a real line, but the footer said “本轮未引用原句”
because the quote changed a final `，` to `。`. The citation stayed as `search`
instead of `quoted`.

Fix (done):

- `normalize_quote_loose()` ignores punctuation for containment.
- `mark_quoted()` and read-line localization fall back to loose matching.
- `_unverified_quotes()` / `_quote_is_observed()` use loose matching for
  observed spans and full-corpus recall.
- Frontend citation mismatch check ignores punctuation.
- Test: `test_mark_quoted_tolerates_terminal_punctuation`.
- Browser/API probe: quote answer now has `引用 1 处`, quoted line 81, no
  “本轮未引用原句”.

### 2. Cross-turn stance drift

Symptom: after “继续”, the same question could silently switch from 李萍 to
洪七公.

Fix (done):

- For an exact repeated question, the server finds the latest `ok` answer with
  the same question and passes `prior_stance` into the agent state.
- Explicit continuation/follow-up wording (继续/接着/那/为什么/展开/etc.) also
  inherits the previous answer as a stance ledger.
- The agent adds a `[立场连续性]` system instruction with that prior answer and
  requires an explicit “我改选…，因为…” when changing.
- Trace: `question_start.prior_stance=true`.
- Probe: 李萍 → “继续” → “为什么不是洪七公？” all kept 李萍.

Remaining:

- The prior stance is a full 800-char answer, not a compact structured claim.
  A future `Stance` object would be cleaner.
- Very indirect topic shifts may still need the model’s judgment; the prompt
  explicitly says to ignore the ledger on a new topic.

### 3. Quote mode read wandering

Symptom: quote questions can spend 4 reads and 60s because the model reads
nearby ranges that miss the search hit.

Fix (done and verified):

- Quote-mode `read_chapter` redirects the first read that misses a search hit
  to the latest hit window, even if the requested start is more than 5 lines
  away.
- After the hit line has been read once in that chapter, later explicit ranges
  are allowed; this avoids repeatedly forcing the same window.
- Explicit “开头/章首/第一次” reads are still exempt.
- Trace: `read_hint_override`.
- Probe: 60.3s / 6 tool calls → 26.9s / 5 tool calls; quoted citation still
  correct (第40章 第267行).

Remaining:

- Could use a deterministic `read_hint` tool call for the first read instead of
  relying on the model, but that is a larger change.
- Non-quote questions still use the model’s requested ranges.


## P1 — reliability and operations

### 4. Provider-level cancel

- `cancel_check` is now threaded through Responses/Chat/Fallback/Resilient
  clients and checked before each attempt and each streamed line.
- Unit test: a stream that emits one delta then observes cancel raises
  `LLMError(kind="cancelled", emitted=True)`.
- A daemon watchdog polls `cancel_check` every 200ms and closes the HTTP
  response; a completely silent socket now unblocks with
  `LLMError(kind="cancelled")`. Unit test: `SilentHTTPResponse`.
- Remaining: non-stream calls still rely on the request timeout; closing a
  socket from another thread is best-effort across Python/urllib versions.

### 5. Fake-provider fault suite

Done unit coverage:

- total deadline with a trickling fake SSE provider;
- primary failure → fallback;
- circuit-open skip;
- emitted error does not fallback;
- stream cancel after partial content;
- retry sleep/deadline bounds;
- HTTP 429 retries then succeeds;
- HTTP 400 request_error does not retry;
- malformed SSE line is skipped while valid deltas still stream.

Still to add:

- a fake-provider integration script committed under `tests/` or `scripts/`;
- E2E in CI (needs a seeded book/library or a synthetic fixture).

CI: `.github/workflows/checks.yml` runs ruff + pytest and `npm ci && lint &&
test && build` on push/PR. Playwright stays local because it needs a seeded
library and a real Chrome channel.

### 6. Durable turn state across restart

Done for the local single-process product:

- `turn_start` is persisted before the worker starts; the question and active
  turn are discoverable from `GET /api/sessions/{id}` (`active_turn`).
- `turn_snapshot` persists the visible draft every 0.75s.
- page refresh renders the question/draft and reattaches to the live runtime
  without a client-held turn id.
- server restart closes an orphaned turn as `interrupted`, preserving the
  question and partial draft and showing a retry.
- second tabs attach to the same runtime; closing a tab does not cancel work.

Still deliberately deferred:

- The original model call does not continue after a server restart. dsh treats
  this as optional auto-resume; this product uses explicit retry.
- There is no durable job queue/Temporal, cross-process writer lease, or exact
  token-level replay after a hard crash. Snapshots bound the partial-text loss
  to the snapshot interval.
- Detail: `docs/TURN_STATE_PERSISTENCE.md`.

### 7. Metrics

- `/api/metrics` includes totals, p50/p95 elapsed/TTFT, LLM counters, circuit
  state, recent turns, fallback and narration on/off.
- Still in-process; resets on restart.
- Next: a small lab metrics view if the product needs history.

## P2 — frontend craft and engineering

### 8. Playwright / visual regression

- Added `@playwright/test`, `playwright.config.ts`, and `e2e/` with:
  - desktop library → session load;
  - narration switch persistence across reload;
  - citation drawer open/Escape and focus trap;
  - 1440 reading measure and composer focus;
  - mobile drawer narration switch + no horizontal overflow;
  - ask card, cancelled/continue, error/retry via deterministic SSE.
- Uses the installed Chrome channel; `npm run test:e2e` (14 tests).
- Visual baselines: `e2e/visual.spec.ts` — library at 390/768/1440, with
  user-specific book rows masked; baselines live in
  `e2e/visual.spec.ts-snapshots/`.
- Still to add: chat-page visual baselines (dynamic messages need masking),
  CI wiring for E2E.
- Disconnect/resume is automated: the POST stream is truncated after two
  events; the app calls `GET /turns/{id}/stream` with `Last-Event-ID: 2` and
  completes the answer.

### 9. 1440 / long content / keyboard / reduced motion

- 1440 reading measure (≤780px) and composer focus verified in Playwright.
- 390 / 768 / 1440 responsive pass: composer visible, no horizontal overflow,
  mobile drawer button visible at 390.
- Long answer: scrolls inside `.chat-scroll`, no page overflow, composer stays
  visible at the bottom.
- Keyboard: citation drawer closes with Escape; composer focus checked.
- Reduced motion: `prefers-reduced-motion: reduce` gives 1ms animation/
  transition duration and one iteration.
- Waiting state: the status line shows a heartbeat-driven elapsed timer
  (`在翻书 · 1:35`), so a slow provider step no longer looks frozen.
- Deterministic SSE states via Playwright route:
  - ask card → choose an option → chosen question sends;
  - cancelled turn → “这轮停在这里” → 继续 resumes;
  - error event → friendly timeout copy → 重试 works.
- Upload dialog: file selection prefills the title, cancel closes it.

### 10. Session list quality

- Old sessions titled “新对话” are backfilled from their first question on the
  next list request, without touching `updated_at` (so they keep their place).
- Each row has a hover/focus delete action with a confirmation; deleting the
  active session returns to the book and selects/creates the next one.
- The confirmation is an in-app modal (same paper/ink styling), not a browser
  `window.confirm`; it shows the session title, “删除后不可恢复”, a cancel
  button and a destructive delete button.
- Deleting the active session disables its session query and optimistically
  removes it from the cached list, so the app does not refetch a 404 while
  navigating away.
- Playwright: delete button appears on hover; cancel keeps the session; confirm
  removes it; disposable session delete API returns 404 afterwards; deleting
  the active session leaves a usable session page with no console errors.
- Still to consider: rename, bulk “清理未命名会话”, max visible list.

### 11. Lab migration

Decision: keep the lab/knowledge panel in `/legacy/?lab=1` as an internal tool.
It is not part of the reader product; porting it would add routes and UI weight
without improving reading. The new reader stays at `/`; the legacy app remains
for debugging priors, wiki, probes and reports.

Revisit only if the knowledge panel needs to be used by non-operators.

## P3 — data and answer quality

### 12. Map coverage

The 射雕 map actually has 郭靖 and 黄蓉 entities, but sampled `first_chapter`
values can be late or wrong (黄蓉 was listed as chapter 11; her real first
scene is chapter 7). The map is navigation, not evidence.

Fix (done):

- First-appearance questions (“第一次出场/初登场/首次出现/最早提到”) get a
  turn-level instruction: search the name, read the earliest hit, confirm the
  character actually appears, then answer.
- If the model tries to answer from `book_memory` without a `search_text` +
  `read_chapter` pass, the agent sends one deterministic retry.
- Probe: “黄蓉第一次出场在第几章？只回答章号和一句话场景，80字内。”
  → 第07章 比武招亲, 张家口酒店 scene, quoted citation line 143, 25.3s,
  6 tool calls, no retry needed.

Remaining:

- Rebuild/backfill the sampled map, or mark `first_chapter` as approximate in
  the card payload. The current safeguard is behavior-level, not data-level.
- Acceptance: 郭靖 first appearance should answer 第01/02章 with a cited line,
  not the map’s chapter 6.

### 13. Verifier / claim checker

`AnswerVerifier` and `ClaimChecker` already existed. Wiring decision:

- `ClaimChecker` is now wired through `BOOKFRIEND_CLAIM_CHECK` (default `off`).
- Off by default because each claim can trigger one judge call; long factual
  answers would add 10–30s.
- When on, it extracts at most 8 claims, requires local snippets, and appends a
  short correction note for contradicted claims; failures fail open with a
  trace event.
- `AnswerVerifier` remains off for reader turns; it rewrites whole answers and
  is better suited to offline/eval runs.

Remaining: a per-turn “严格核对” switch if readers want it without an env var.

### 14. Real corpus replacement acceptance

Done:

- `test_replace_book_text_keeps_sessions_and_archives_knowledge` now appends a
  turn with the old fingerprint before replacement and asserts the old turn is
  returned with `stale_corpus=true` afterwards.
- Real API/browser probe on a disposable book:
  1. uploaded “替换验收书”, created a session, appended an old turn with a
     quoted citation;
  2. replaced the text via `POST /api/books/{id}/replace`;
  3. opened the session: stale banner
     “这条回答基于旧正文，替换后仅作历史保留。” shown, citation button
     count **0**, no console errors.
- Old citations are now hidden for stale turns so they cannot point at
  rewritten line numbers.
- Temporary book directory removed after the probe.

Decision: keep old turns as history (with the banner) rather than forking a new
session; deleting is available per session.

### 15. Long-turn latency

Measured after the read-hint change:

- Quote question: 60.3s / 6 tools → 26.9s / 5 tools with the same correct
  quoted citation (第40章 第267行).
- First-appearance question: 25.3s / 6 tools, quoted line 143.
- “继续” comparison follow-up: 86.8s; trace shows the final LLM call alone is
  30.1s, and the first planning call 32.4s. Tools are not the bottleneck here.
- Narration can be disabled per reader; quote mode is now ~27s on the canonical
  probe.

Remaining levers: faster/cheaper model for tool planning, fewer planning
tokens, or provider-side streaming speed. These are model/architecture choices,
not frontend fixes.

## Session completion criteria

This pass can stop when:

1. citation punctuation and stance continuity are verified in browser/SSE;
2. quote read-hint change is verified with a quote question;
3. provider cancel unit test passes;
4. frontend lint/test/build and backend ruff/pytest pass;
5. docs and commits are updated.

All five are met. Items 8–15 are now either done (with evidence above) or
reduced to explicit follow-ups: chat visual baselines, CI wiring, a per-turn
strict-check switch, map data rebuild, non-stream cancel, and faster planning.
