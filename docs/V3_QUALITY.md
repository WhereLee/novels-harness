# V3 Quality Pass

Status: in progress

## Product order

1. Quality: close-reading answers grounded in the uploaded original text.
2. Performance: keep the agent loop responsive and bounded.
3. Cost: avoid unnecessary model calls, redundant context and duplicate entry points.

## Direction

The product is a single-book / single-deployment reading companion:

- raw text is the only evidence;
- `memory/` and `profile.json` are navigation/style, never evidence;
- Wiki facts are evidence-linked candidates, promoted manually;
- reading priors are book-level strategy, selected by probes;
- knowledge evolution is human-in-the-loop, not autonomous learning.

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
  file on every turn. The server also reuses one `Book` per book+fingerprint.
- `min_citations` counts `read_chapter` spans only; search hits are candidates,
  not citations.
- Journal keeps quoted citations ahead of search hits when applying its
  12-citation cap.
- Removed benchmark/chat entry points that duplicated config and data paths.

## Remaining decisions

1. Profile scope: book-level or reader-level? Current code stores user notes in
   the per-book `profile.json`.
2. Prior scope: book-level editorial strategy or reader-level strategy? Current
   code is book-level.
3. Corpus replacement: re-upload creates a new `book_id`; there is no replace /
   migrate flow.
4. Autonomous flywheel: probes are still manual; no user feedback or automatic
   failure-to-probe generation.
5. Memory cards: only `chapter_map` is generated for uploaded books; character /
   scene cards are optional and currently empty.

## Acceptance tests added / updated

- quote provenance (`quoted` vs `search`/`read`)
- real-but-unread quote is kept, fabricated quote is marked
- Journal full-answer retrieval in Librarian
- Librarian source-budget starvation
- backfill uses session fingerprint
- probe hash changes when probe content changes
- context budget default summary tokens

Run: `python -m pytest -q` and `cd web && npm run build`.
