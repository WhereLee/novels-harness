# V3 Quality Pass

Status: core quality pass complete; remaining items are product-scope decisions.

## Product order

1. Quality: close-reading answers grounded in the uploaded original text.
2. Performance: keep the agent loop responsive and bounded.
3. Cost: avoid unnecessary model calls, redundant context and duplicate entry points.

## Direction

The product is a single-book / single-deployment reading companion:

- raw text is the only evidence;
- `memory/` and `profile.json` are navigation/style, never evidence;
- Wiki facts are evidence-linked candidates, promoted manually;
- reader preferences are per-reader (`readers/<id>.json`);
- structured book navigation lives in `book_map.db`;
- reading priors are an optional book-level experiment, off by default;
- knowledge evolution is human-in-the-loop, not autonomous learning.

## Added in this pass

- `ReaderProfile` (`readers/<id>.json`): per-reader preferences, boundaries,
  angles, reading progress and open questions, separated from the book profile.
- `BookMap` (`book_map.db`): SQLite-backed navigation map for chapters,
  characters and scenes, rebuilt from `memory/*.json`.
- On-demand “建阅读地图” API/UI: an LLM reads a bounded chapter sample and
  writes chapter/character/scene navigation, with chapter-number validation.
- Reader preferences are injected into the chat prompt separately from the
  book profile; old `profile.json` notes migrate into `readers/local.json`.
- In-place corpus replacement: raw text is swapped atomically, the fingerprint
  is recomputed, stale profile/book map/memory cards are removed, sessions and
  reader preferences survive, and old Wiki/priors are archived.

## Removed in this pass

- `bookfriend/cli.py` benchmark/chat wrapper.
- `bookfriend/runner.py`, `chat.py`, `dialogue.py`, `challenges.py`, `factbench.py`, `webtest.py`.
- old `novel_harness/{cli,runner,harness,prompts,tools,report}.py`.
- `scripts/` legacy report/memory builders.
- `data/book_memory/` static cards (the product library uses per-book `memory/chapter_map.json`).
- `ProbeCase.checks` (accepted but never evaluated).

The only product entry point is now `bookfriend` / `python -m bookfriend`, which starts the FastAPI app.

## Evidence model

`src/bookfriend/evidence.py`:

- `EvidenceSpan(chapter, start, end, text, kind, title)`
- `kind`: `read`, `search`, `quoted`, `external`
- `spans_from_observation()` / `spans_from_tool_trace()`
- `mark_quoted()` marks spans that the final answer actually quoted
- `citations_from_spans()` deduplicates by chapter/line/quote hash

This separates "what the model read" from "what the answer quoted". The UI
shows `quoted` as 引用 and other spans as 原文/查过.

## Correctness fixes

- `_backfill_journal` now uses the session's `corpus_fingerprint`, not the
  current book fingerprint. Legacy sessions have an empty fingerprint and are
  kept as unknown rather than silently stamped as current.
- Librarian source budget: entries starved by the 24k source budget no longer
  advance the Journal cursor; they are retried next run.
- Librarian can read the full answer from the session when a Journal excerpt is
  truncated (up to 3000 chars in the prompt).
- Verifier and claim checker are best-effort: failures add a trace event and
  keep the original answer; verifier tool calls are counted in usage and old
  observations are compacted.
- `web_search` no longer disables local quote/claim checks for the whole turn.
- `_probe_set_hash` includes question/expect/kind/holdout, not just ids.
- `MAX_JOBS` only prunes finished jobs.
- Upload ingestion runs in a thread pool instead of blocking the event loop.

## Cost / performance changes

- Compaction summary default output budget: 12000 -> 2000 tokens.
- Profile sampling: 80000 -> 40000 chars, 80 -> 60 lines per chapter.
- `search_text.max_hits` is capped at 200.
- `book_memory` default limit aligned to 40 (the implementation cap).
- `BookProfile.summary()` is capped at 4000 chars when injected.
- Profile sampling is spread across at most 24 chapters (40k chars, 60 lines
  per chapter), instead of exhausting the budget on early chapters.
- `BookMemory.query("all")` respects the limit for characters.
- `Book` and `SessionStore` caches avoid re-reading the whole corpus / session
  file on every turn. The server also reuses one `Book` per book+fingerprint
  and caches the book id for a session.
- `Book.read` returns `requested_end` and `truncated`; the process panel marks
  a truncated read instead of letting the model assume it saw the full range.
- Quote verification now returns immediately when there are no quote candidates
  and avoids loading `full_text()` when all quotes were observed this turn.
- `book_map` keeps every chapter; it no longer truncates chapter_map to 200.
- Map build runs a best-effort second pass for chapters the main prompt skipped:
  batches of 6 chapters with 40 opening lines + a 20-line middle sample, capped
  at 24k chars / 64 chapters per build, one summary per chapter. Rebuild raised
  coverage from 12/41 to 41/41 chapters in ~190s; e.g. 第14章 now includes the
  mid-chapter 梅超风 fight instead of only the opening 归云庄 scene.
- Anti-spoiler was explicitly rejected as a product goal: this is a post-reading
  discussion companion, not a spoiler-free reader. Map summaries may name
  deaths, culprits, reveals and endings; the five summaries softened during the
  spoiler experiment (seq 16/27/35/36/37) were restored. The map remains
  navigation, never evidence, but it is allowed to spoil.
- Map build input now labels every sample header and chapter with the file
  sequence number (`[seq=N]` / `N:title`), and the model must copy the chapter
  title. The builder matches by title first, because books with a “序” made the
  model's numeric `seq` shift by one and store summaries under the wrong title.
- `list_chapters` supports `start/limit` paging (default 80) and reports
  `total_chapters`; large books no longer dump the whole directory into context.
- Book/session/profile/reader writes are atomic; the background profile builder
  checks the latest corpus fingerprint before saving, so a replace cannot be
  overwritten by a stale profile thread.
- SSE disconnect sets the session cancel event; book cache is an LRU (default 8).
- Streaming callbacks check cancellation, so Stop aborts an in-flight LLM
  stream instead of waiting for the whole completion.
- Default answer output cap is 4096 tokens; prompt asks for 800–1500 chars
  unless the reader explicitly asks to expand.
- Search tool reports truncation and recommends narrower keywords / `stats` /
  `chapter`; unquoted `原文：...` is recognized as a source cue.
- `search_text` default hits lowered 60 -> 24 and hit snippets clipped to ~180
  chars; the schema recommends 8–12 hits for broad keywords and `read_chapter`
  for exact quotations. This addresses the 27k-char search observations seen in
  a cold-session turn.
- Spaced Chinese patterns are also tried as a contiguous phrase first. If the
  phrase has ≤1/10 of the broad AND hits (and at least one hit), the phrase
  result wins: “饶 你 性命” went from 3119 broad hits to 4 exact hits;
  “郭靖 三次” from 3247 to 1. “帮主 传 黄蓉” stays broad because the phrase has
  no hit. This turns an over-broad planning step into a targeted chapter hit.
- `book_memory` no-match responses report the real card count and, for scene
  queries, the matched character's key chapters. Successful map reads say the
  cards are navigation only and must be verified by `read_chapter`.
- Quote checks ignore model self-labels such as `我的判断（非原文）`; the
  unverified disclaimer is appended at most once and no longer quotes its own
  labels, preventing finalize from re-detecting and duplicating it.
- Unquoted `原文：...` extraction now stops at quote marks and does not swallow
  the narration after a quoted citation; this produced a malformed disclaimer
  in a value-question turn.
- Quoted-span extraction pairs every adjacent quote mark before filtering by
  length.  The old `{12,}` regex skipped short emphasis quotes and stretched
  one span across narration, causing composite-quote retries.  Short quotes are
  still ignored by the verifier, but they no longer break pairing.
- Read citations that answer a quote now point at the quoted numbered line
  (not the start of the read range); duplicate quoted citations on the same
  line are collapsed in `citations_from_spans`. Citation anchoring uses all
  paired long quotes (`extract_quoted_texts`), while verification keeps the
  stricter cue-based extraction.
- Explicit user requests such as `不要用工具 / 只按前面说过的 / 不查新资料`
  disable tool schemas for the turn, skip source/quote retries, and rely on
  prior verified context. The model was otherwise spending four tools plus two
  retries on a “no new lookup” opinion question.
- `不要查原文` is not treated as “no tools”: if the user also mentions the map,
  only `book_memory` is exposed (`tool_mode=map_only`) and original-text
  verification retries are skipped. Disabling every tool made a map question
  hallucinate a long unrelated essay.
- Only explicit limit phrases (`1500 字内`, `用 80 字`, `两三句话`) are parsed;
  bare `第300字` / `这本书有 300 字` no longer trigger. The number is a strong
  target, not a mechanical cut: an answer over 1.2x gets one retry that combines
  quote cleanup with compression, and may keep a slight overage when needed to
  preserve a requested item or key evidence. A 2845-token draft became 1089
  chars this way.
- We deliberately do **not** truncate streamed answers at the explicit limit:
  cutting a long answer can remove the third item or the qualifying evidence.
  The limit is enforced by the prompt plus one post-generation compression /
  quote retry, with the 4096 output cap and turn budget as outer bounds. This is
  the quality-first choice; the earlier 1.1x stream cut was removed.
- Main-turn hard caps default to 12 steps / 12 tool calls / 180s (`BOOKFRIEND_MAX_STEPS`,
  `BOOKFRIEND_MAX_TOOL_CALLS`, `BOOKFRIEND_TIME_BUDGET_S` override them); the
  research child is 8/6/90s. Previously 80/60/900s let a wandering turn run for
  minutes before any limit applied.
- After 3 `read_chapter` calls the agent nudges “answer if you have enough”;
  at 5 reads it removes tools and forces a final answer.
- After two `search_text`/`stats` calls without a read, those tools are removed
  for the rest of the turn, not just nudged. The model had been ignoring the
  nudge and issuing six broad searches plus a useless wiki lookup on the
  三次饶命 question; it must then `read_chapter` or answer.
- Removed tools are also rejected at execution time. The model ignored the
  absent schema and still emitted `search_text` calls, so `allowed_tools` is now
  checked before `BookTools.execute`; blocked calls return a note instead of
  running.
- Tool-phase reasoning has a 45s wall-clock budget
  (`BOOKFRIEND_TOOL_STEP_TIMEOUT_S`). If exceeded, that call is abandoned and a
  nudge asks for the one necessary tool or an answer; after two timeouts tools
  are disabled. This targets the observed 45s/87s planning steps. Final answer
  text is not truncated; only an overlong reasoning phase is interrupted.
  Recent 35s/89s spot checks had no single reasoning phase over 45s, so the
  budget did not fire; it is a backstop, not a universal speedup.
- Research subagents are off by default (`BOOKFRIEND_ENABLE_RESEARCH=on` to
  opt in); the model repeatedly chose them on multi-hop questions and added
  30–90s per call with little benefit. When enabled they are capped at 8 steps /
  6 tools / 90s (was 30/24/300s), removed for requests of ≤400 characters, and
  removed after the main agent has read 3 passages.
- `BOOKFRIEND_READ_MAX_CHARS` docs/default aligned at 60000.
- `min_citations` counts `read_chapter` spans only; search hits are candidates,
  not citations.
- Journal keeps quoted citations ahead of search hits when applying its
  12-citation cap.
- Removed benchmark/chat entry points that duplicated config and data paths.
- Corpus replacement is now staged as one backup/rollback unit: raw, memory,
  profile/book_map and book.json restore together on failure. A per-book work
  lock rejects replacement during chat/compact/knowledge jobs and blocks new
  work during replacement; same-fingerprint uploads preserve navigation/profile
  and skip knowledge archival.
- Citation provenance is stored on the turn from live observed spans, not
  reconstructed from the 4k trace summary. Cross-line quotes map to their real
  start/end lines; stale-corpus turns hide old citations.
- New turns store their corpus fingerprint; backfill uses the turn fingerprint;
  legacy books with an empty book fingerprint are backfilled on load.
- Forced final answers get one quote/length quality pass. Tool-phase reasoning
  has a 45s wall-clock backstop (`BOOKFRIEND_TOOL_STEP_TIMEOUT_S`), observed
  firing on a 171s turn.
- Verifier execution now enforces its tool whitelist; corrupt `BookMemory`
  JSON degrades to empty navigation; tool mode/length parsing reads the raw
  question, not the previous-answer ledger; length units support 1–6 digits and
  `万`; `BookMap.query("all")` returns chapter/scene previews.

## Current assumptions

1. Single deployment. Book profile is book-level; reader preferences are
   per-reader and default to `readers/local.json`.
2. Human-in-the-loop curation, not an autonomous flywheel. Probes are manual;
   there is no automatic user-feedback ingestion.
3. Re-upload creates a new `book_id`; in-place text replacement is available at
   `POST /api/books/{id}/replace` (sessions/reader preferences survive; old
   Wiki/priors are archived).
4. Memory cards are optional. A book map can be built on demand into
   `book_map.db`; uploaded books still get `chapter_map` immediately.
5. SQLite is the only database needed at this scale; Redis/MQ/MySQL/PG are not
   part of the Python runtime.
6. Book-level prior selection is opt-in (`BOOKFRIEND_USE_PRIOR=on`); new
   sessions do not pin a global prior by default.

## E2E browser loop (2026-12-09)

Ran continuous chat against the uploaded 《射雕英雄传》 through the real UI.

Observed problems and fixes:

- Turn 3/4: broad regex/space searches produced 95–2006 hits and 60-item
  truncation; model wasted reads on the wrong chapter. Added stronger tool
  guidance for space-separated keywords and a `truncated` note suggesting
  `stats`, a narrower query or `chapter`.
- Turn 4: answer quoted many lines but the UI drawer exposed all 60+ search
  hits. Citations are now capped at 12, quoted-first, and the button shows
  `引用 N · 查过 M`.
- Turn 6: model wrote `原文：...` without quotation marks; it escaped citation
  detection and produced no citation link. Added unquoted source-cue detection
  and verification.
- Citation drawer showed file seq (e.g. 第 19 章) while the book title is
  第 18 章; the drawer now uses the chapter title.
- Quote retry could make the final answer narrate the correction. The retry
  prompt now says not to explain the internal check.

Turn 7 after fixes: 3 LLM calls, 2 tools, 12.5s; source retry fired, the
unquoted `原文：` quote was verified, and the UI showed `引用 1 · 查过 0`.

## Acceptance tests added / updated

- quote provenance (`quoted` vs `search`/`read`)
- real-but-unread quote is kept, fabricated quote is marked
- Journal full-answer retrieval in Librarian
- Librarian source-budget starvation
- backfill uses session fingerprint
- probe hash changes when probe content changes
- context budget default summary tokens
- reader profile add/remove/roundtrip/migration
- book map SQLite queries, sync and LLM map validation
- session/book caches and truncation reports
- in-place corpus replacement archives knowledge and keeps sessions

Run: `python -m pytest -q` and `cd web && npm run build`.

Last recorded automated result: 324 Python tests passed before the E2E-only
phase. The E2E changes are validated through the browser/Journal loop; pytest
was intentionally not re-run in this phase.

## Quality audit (2026-12-10)

Reviewed README / SCOPE / ARCHITECTURE and the E2E changes against the product
order (quality → performance → cost) and the evaluation rubric.

Findings:

- README/SCOPE still advertised 80/60/900 budgets, 60 search hits and the
  research subagent as default. Those drifted from the code; now aligned.
- A 1.1x streamed-answer cut had been added for latency. Review + external
  practice both warn that truncation can remove requested items/evidence, so it
  was removed. Explicit limits are now prompt + one post-generation compression
  retry, under the 4096 output cap.
- Phrase-first search, quote-line anchoring, map title matching, search/read
  gates and execution-time tool rejection are kept: they improved evidence and
  reduced retrieval thrash without changing what counts as evidence.
- Research stays opt-in. The main loop produced a 931-char, fully cited
  three-instance answer without it in 143s; simple/compact turns are 4–50s.
- Remaining quality gaps: 29/41 chapter summaries are still opening-line
  fallbacks; tool-phase planning can dominate multi-hop latency; failed turns
  remain visible in the session list; larger books are untested.

Post-change browser tests: map spoilers are allowed again (4.1s); 120- and
60-char no-tool answers kept all three requested items; a direct “杨康怎么死”
spoiler question answered correctly in 82 chars, but took 150s because tool-phase
planning consumed 45s + 87s. The next changes should target that planning cost,
not add more global heuristics.

## Resume notes

- Branch: `feat/v3-quality`.
- Checkpoints: `adfe127` (legacy CLI/evidence), `b4a81ea` (caches/ingestion),
  `9ef26be` (polish/docs).
- Product entry point: `bookfriend` / `python -m bookfriend`.
- Do not reintroduce `bookfriend/cli.py` benchmark/chat commands or
  `data/book_memory`; those paths were deliberately removed.
- Remaining product decisions: profile/prior scope (currently book-level),
  corpus replacement flow, autonomous flywheel, optional character/scene cards.

