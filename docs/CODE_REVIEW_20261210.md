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

## Fixed in the follow-up implementation pass

- **Corpus replacement is now staged**: raw, memory, profile/book_map and
  book.json are backed up together; failures restore all of them; backups are
  deleted only after `book.json` saves. Same-fingerprint uploads preserve
  profile/book_map and skip knowledge archival. Rollback and success paths were
  exercised with standalone scripts.
- **Book-level replacement lock**: active chat/compact and knowledge jobs block
  replacement (409); replacement blocks new chat/compact/knowledge/session work;
  profile writes check the fingerprint under the same work lock.
- **Citation provenance is stored at turn time** from live `observed_spans`
  instead of being reconstructed from a 4k-truncated trace. Session and Journal
  store `citations`; `get_session`/Journal use stored values for new turns.
- **Cross-line quote localization** now maps a multi-line quote to its actual
  start/end line; verified with a numbered two-line span.
- **Turn fingerprint/stale citations**: new turns store their corpus
  fingerprint; backfill uses the turn fingerprint; old citations are hidden
  when the turn fingerprint differs from the current corpus.
- **Verifier tool whitelist**: tool calls outside `_VERIFY_NAMES` are rejected
  before execution; test added.
- **BookMemory corruption**: invalid/missing JSON degrades to empty navigation
  instead of breaking agent construction.
- **Raw-question parsing**: tool mode and length limits now read `question`,
  not the concatenated ledger/previous-answer text.
- **Length units**: 1–6 digit limits plus `2万字` / `1.5 万字` are parsed.
- **BookMap query("all")** now returns chapter and scene previews too.
- **Forced final answers** get one quote/length quality pass; the earlier
  forced path could bypass both.

## Open P0 / P1 issues (not yet fixed)

- **Archived Wiki/prior cannot regenerate after replacement** (`librarian.py`):
  stable IDs are book_id+claim/content, so an archived item with the same ID is
  skipped forever even when the new corpus supports it.
- **Session/Journal anchors after replacement are mostly fixed**: history and
  Journal anchors now filter by corpus fingerprint (with meta fallback), stale
  citations are hidden, and the reader shows “这条回答基于旧正文”. Session meta
  still stores only its creation-time fingerprint; a fork-new-session policy is
  still undecided.
- **Verifier/claim check is not wired into the Web path** (`server.py`): the
  verifier implementation now has a tool whitelist, but `send_message` does not
  pass `verify=True`/`claim_check=True`, and both paths lack cancel/deadline.
- **Tool-phase budget is partly fixed** (`agent.py`, `llm.py`): per-call tool
  budget and the 45s step timeout now apply to content deltas as well as
  reasoning; provider retry/backoff sleep and the final-answer call still lack a
  hard deadline, and cancel is not checked during retry sleep.
- **Frontend session races are partly fixed** (`ChatView.tsx`): `loadSession`
  now has a generation guard, cancel checks non-2xx, and `stale_corpus` is typed
  and displayed. Failed/cancelled turn duplication and retry edge cases still
  need a browser pass.
- **Replacement backup cleanup**: rollback is best-effort; if a restore rename
  fails, old backups are retained but the API cannot surface their paths.

## Selected P2/P3

- Same corpus fingerprint upload preserves profile/book_map/memory, but Wiki/
  prior archival behavior still needs a product decision.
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
- `JournalEntry.answer_truncated` off-by-one; `SessionStore` append lacks fsync.

## Test gaps worth adding

- Tool execution/LLM retry deadline and cancel.
- Archived knowledge regeneration after replacement.
- Verifier disabled/enabled product decision and cancel path.
- Frontend fast session switching, failed-turn retry, cancel failure.
- Replacement rollback under a forced restore failure (backups must remain).
- Forced final-answer quality pass under a real 100-char request.
- `.env` startup self-check in deployment smoke tests.

## Suggested order

1. Archived-knowledge regeneration + remaining Session/Journal anchor filtering.
2. Full turn deadline/cancel across tool execution and provider retries;
   decide whether the Web path enables verifier/claim check.
3. Frontend session races and stale-turn display.
4. Map/KnowledgeDB mtime/schema hardening and Librarian source-budget fixes.
5. Only then add new product surface.
