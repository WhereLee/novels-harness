# Code Review 2026-12-10

Read-only review by a subagent; no pytest, no file edits by the reviewer. Scope:
all `src/bookfriend` and `src/novel_harness` Python modules, key `web/src`
components/types/api, config, tests and current docs. CSS and some tests were
sampled rather than read line-by-line.

Product invariants used for the review:

- post-reading discussion; spoilers allowed, no global anti-spoiler mode;
- original text is the only evidence; map/profile/wiki are navigation;
- quality first, then performance/cost;
- explicit length is a strong target, but never a reason to truncate the answer;
- research off by default; bounded agent loop;
- no vector retrieval; SQLite is sufficient.

## Fixed immediately after the review

1. **`.env` loaded after server constants** (`server.py`): model/library/auth
   module constants were read before `load_env()`, so `.env` model, library root
   and HMAC secret could be ignored. `load_env()` now runs before the constants.
   Verified with a temp `.env`: model/library/auth all took effect.
2. **Tool preamble could become the final answer** (`agent.py`): `last_content`
   was updated even when the response contained tool calls. A forced/timeout
   finish could return “我先查一下……” as the answer. `last_content` is now only
   set for responses with no tool calls.
3. **Book profile could inject anti-spoiler boundaries** (`profile.py`): the
   auto profile prompt suggested `不要提前揭凶手`; `BookProfile.summary()`
   injected boundaries into the system prompt. Prompt example is now neutral and
   spoiler-like boundaries are filtered from the book summary. Reader-owned
   preferences are unchanged.
4. **`.env.example` defaults drifted** from 12/12/180/24 to 80/60/900/60; updated
   and added `BOOKFRIEND_TOOL_STEP_TIMEOUT_S` / `BOOKFRIEND_ENABLE_RESEARCH`.
5. **`ProbeJudge` treated `"false"` as true**; string booleans are now parsed
   explicitly.

## Open P0 / P1 issues (not yet fixed)

- **Corpus replacement is not transactional** (`ingest.py:325-385`): raw is
  swapped before memory/book_map/profile are rebuilt; a failure can leave old
  raw with new memory, or delete the only old copy. Need a single staged
  directory/rollback for raw + memory + book.json, and no deletion before the
  new tree is verified.
- **Replace has no book-level lock with active chat/knowledge jobs**
  (`server.py`): an old Agent or background job can write old coordinates or an
  old fingerprint back after replacement. Need a per-book replacement lock and
  fingerprint-checked saves.
- **Citation provenance is rebuilt from a 4k-truncated tool trace**
  (`agent.py`, `server.py`, `evidence.py`): a quote after 4000 chars loses its
  true line; cross-line quotes also fall back to the read-range start. Persist
  full evidence spans/line maps instead of reconstructing from summaries.
- **Session/Journal fingerprint after replacement** (`sessions.py`): session meta
  fingerprint is creation-time only; backfilled Journal entries can carry the
  old fingerprint, and old citations/anchors can point at new text.
- **Archived Wiki/prior cannot regenerate after replacement** (`librarian.py`):
  stable IDs are book_id+claim/content, so an archived item with the same ID is
  skipped forever even when the new corpus supports it.
- **Verifier has no runtime tool whitelist** (`verify.py`): the model can call
  tools outside `VERIFY_TOOLS`; research is also constructible independently of
  the env flag. Web currently does not enable verifier/claim check at all, so
  the quality guards are implemented but not wired.
- **Tool-phase budget is incomplete** (`agent.py`, `llm.py`): the 45s timeout
  only watches reasoning callbacks; tool execution, provider retries/backoff and
  fallback can exceed the turn budget, and cancel is not checked during retry
  sleep.
- **`BookMemory` crashes on corrupt JSON** (`memory.py`): no JSON/OSError guard;
  a half-written chapter map prevents all chat for the book. Memory JSON should
  be atomic and load failures should degrade to empty navigation.
- **Tool mode/length parsing can read the ledger** (`agent.py`, `state.py`):
  `user_content` includes `ai_last_stance`; previous answers containing
  “不要查/300 字” can wrongly disable tools or set a length limit for the next
  question. Parse only the raw user question.
- **Frontend session races** (`ChatView.tsx`): `loadSession` has no
  generation/abort guard; failed/cancelled user messages can be hidden then
  reappear on refresh, and cancel ignores non-2xx responses.

## Selected P2/P3

- Same corpus fingerprint upload still archives Wiki/prior/profile.
- `BookMap`/`KnowledgeDB` trust mtimes and can commit empty tables after a
  partial read.
- Librarian source budget can starve entries that reuse an existing source.
- Regex `stats` and `search_text` have no timeout; catastrophic backtracking can
  block a worker.
- Context compaction can return without compacting when the recent window is
  too large or the boundary is assistant-first.
- `get_session`/Journal backfill/KnowledgeDB rebuild are O(all history).
- HMAC middleware buffers full uploads and protects static assets.
- Internal auth and static asset deployment behavior need documentation.
- 2–4 digit length parser misses `10000 字` / `2万字`; add units and 5–6 digits.
- `BookMap.query("all")` returns characters only.
- `JournalEntry.answer_truncated` off-by-one; `SessionStore` append lacks fsync.
- `LibraryView` hardcodes `MIMO_API_KEY` in a hint.

## Test gaps worth adding

- `.env` load order and startup self-check.
- Replace failure/rollback and replace-vs-chat concurrency.
- Citation after >4000-char read and cross-line quotes.
- Verifier tool whitelist; verifier disabled/enabled product decision.
- 10000/2万/中文数字 length parsing; ledger text must not affect the turn.
- Tool execution/LLM retry deadline and cancel.
- Corrupt `chapter_map.json` should not block chat.
- Archived knowledge regeneration after replacement.
- `ProbeJudge` string booleans (fixed; test added).
- Frontend fast session switching, failed-turn retry, cancel failure.

## Suggested order

1. Corpus replacement transaction + book lock + fingerprint-checked saves.
2. Citation provenance (full spans/line mapping, no 4k reverse-engineering).
3. Session/Journal fingerprint and archived-knowledge regeneration.
4. Final-answer semantics and full turn deadline/cancel; verifier whitelist.
5. Product-drift cleanup: ledger parsing, length units, docs/defaults, profile
   boundaries (profile part fixed).
