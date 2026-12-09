# V3 E2E Optimization Log

Live browser session against the uploaded 《射雕英雄传》. No pytest runs; the
loop is: real UI question → backend Journal/trace/usage → code/prompt/index
change → restart → repeat.

## Baseline turns

| turn | question type | elapsed | LLM/tool | notes |
|---:|---|---:|---|---|
| 1 | 华山论剑武功 | 46.6s | 10 steps | normal |
| 2 | 五绝对彼此评价 | 136.6s | 9 steps | long answer |
| 3 | 黄药师是否亲口评价 | 99.2s | 9 steps | one quote retry |
| 4 | 桃花岛黄药师/洪七公交手 | 173.8s | 5 LLM / 5 tools | search 2006→60, wrong chapter read first |
| 5 | 谁占上风 + 原句 | 10.8s | 3 tools | exact search after guidance |
| 6 | 只给第19章原句 | 4.5s | 0 tools | unquoted `原文：` missed |
| 7 | 同上，验证修复 | 12.5s | 3 LLM / 2 tools | source retry + quoted citation |

Changes made from this data: search guidance/truncation note, citation cap and
quoted/checked split, chapter-title drawer, unquoted source-cue detection, quote
retry meta suppression.

## Iteration 2: multi-hop + cancellation

Question: 郭靖与欧阳锋三次饶命之约，具体哪三次、为什么饶。

First attempt:

- 14 steps, 8 tools, 5 LLM calls, 84.5k prompt, 8.8k completion;
- final LLM call alone took 211s and was still generating; manual stop saved a
  cancelled turn after 308.7s total.

Changes:

- cancel checks inside streaming `delta` / `reasoning` callbacks, raising a
  private `_TurnCancelled` and returning a cancelled turn immediately;
- default answer output cap `BOOKFRIEND_MAX_OUTPUT_TOKENS=4096`;
- prompt length guidance: default 800–1500 chars, expand only when asked.

Verification:

- stop test after 8s: turn persisted as cancelled in 12.7s (was 308.7s).
- same multi-hop question after fixes: 38.6s, 3 LLM calls, 4 tools,
  2.3k completion tokens, 4 quoted citations.

## Iteration 3: book map, map honesty, search size

Built the SQLite book map from the real book (41 chapters, 30 characters,
11 scenes). The first build failed on invalid JSON; the builder now retries once
with a smaller request and its own 8k output cap.

Observed:

- “use the map to list scenes involving 黄蓉” took 126.6s, 5 LLM calls, 5 tools
  and 12 citations. Two extra LLM calls came from a false quote retry on the
  model's own sentence labelled `我的判断（非原文）`; the unverified note was
  appended twice.
- `book_memory` returned no scenes for 黄蓉 and the model told the reader the
  book had no scene cards at all. The map has 11 scenes; they just do not store
  character names.
- A later scene-card question returned `本书共 11 条场景卡` plus 黄蓉's key
  chapters in 12.4s, 2 LLM calls, 1 tool.

Changes:

- ignore quotes whose local context says `非原文` / `没在原文` / `我的判断` /
  `待核`; never append the unverified disclaimer twice; labels in the
  disclaimer no longer use quote marks, so finalize cannot re-detect them.
- book_memory no-match now reports the true card count and (for scenes) the
  matched character's key chapters; successful map reads carry a
  “navigation only, verify with read_chapter” note.
- default `search_text` hits reduced 60 → 24; hit snippets clipped to 180 chars;
  schema tells the model to use 8–12 hits for broad keywords and to read the
  chapter for exact quotes. This targets the 27k chars of search output seen in
  the cold-session turn.

Cold session (first turn, 洪七公传位):
33.8s, 4 LLM calls, 4 tools, 82.7k prompt (57.7k cached), 1.15k completion.
Two broad searches alone returned ~27k chars of hits; that is the next size
target. The quote retry was a composite paraphrase with ellipsis, not a fake
verbatim quote.

## Iteration 4: respect “don't look it up”

Follow-up in the 2-turn session: “只按前一轮已经查到的内容，不查新资料”.
The model still ran 2 searches + 2 reads, triggered `source_retry`, then a quote
retry, ending at 35.4s / 5 LLM calls / 4 tools for an opinion question. The
disclaimer label was malformed because unquoted `原文：` extraction swallowed a
quoted sentence plus the following narration.

Changes:

- `_NO_TOOL_REQUEST_RE` detects `不要查 / 不用查 / 只按前面说过的 /
  不查新资料`; those turns pass no tool schemas, set `tools_forbidden=true` in
  the trace, and skip source/quote retries.
- Unquoted `原文：` extraction has a negative lookahead for quote marks and its
  capture excludes quote marks/punctuation, so it no longer swallows narration.
- Disclaimer labels strip quote marks.

Verification:

- same “don't look it up” question: 13.5s, 1 LLM call, 0 tools, 3.0k prompt.
- cold rerun of the 洪七公传位 question after the search/quote fixes: 31.3s,
  3 LLM calls, 4 tools, 25.0k prompt (was 82.7k), 912 completion, no retries.
  Search used `max_hits=12`; read ranges were targeted; final answer had a
  2-sentence judgment plus two sourced passages.

## Iteration 5: quote anchoring

The same cold answer used straight ASCII quotes for both emphasis (`"会拿主意"`,
`"武功"`) and citations. The old `{12,}` quote regex skipped the short emphasis
pairs and stretched one candidate across narration, so a retry saw a composite
quote. Citation reload also anchored the answer's quotes at the read-range start
(line 140) instead of the quoted line (153/165).

Changes:

- pair every adjacent quote mark first and filter by length afterwards; the
  verifier still ignores short quotes, but they no longer break pairing.
- citation anchoring uses all paired long quotes (`extract_quoted_texts`);
  verification keeps the stricter cue-based extractor.
- read citations are split to the numbered line containing the quote; duplicate
  quoted citations on the same line are collapsed.

Re-loading the old cold turn with the new code now shows `引用 4 · 查过 6` and
the quoted entries point at lines 153, 165, 475, 479 instead of 140.

## Iteration 6: map alignment + map-only mode

The rebuilt map still stored some LLM chapter summaries under the wrong title:
the book starts with a “序”, so the model treated 第03章 as seq 3 while the
file index is 4. The rebuilt map now labels every sample header with
`[seq=N]`, asks for the chapter title, and matches by title first. After the
rebuild (41 chapters / 30 characters / 11 scenes), 第03章 大漠风沙 correctly
shows “焦木圆寂后，丘处机与江南七怪议和……”.

A map question that said “不要查原文” initially disabled every tool and the
model hallucinated a long unrelated essay. The turn was stopped after ~73s.
`tool_mode` now distinguishes:

- `none`: `不要用工具 / 只按前面说过的 / 不查新资料` -> no tools;
- `map_only`: mentions 地图 plus `不要查原文` -> only `book_memory`;
- `all`: normal.

Verification of `map_only` on 第03章: 8.2s, 2 LLM calls, 1 `book_memory` call,
6.4k prompt, answer exactly the aligned card summary + navigation note.

Remaining latency is final-answer generation (22.1s for 653 tokens in that
turn); tool/planning calls are 2–6s.

## Next iterations

- Inspect prompt/cache composition and trim duplication if safe.
- Consider a two-pass map build (all chapter summaries first, then cast/scenes)
  so navigation covers every chapter instead of falling back to opening lines.
- Clean up or hide failed/error turns so they do not remain in the session
  history after a retry.
- Test a book with many chapters and a cold session with no prior context.
