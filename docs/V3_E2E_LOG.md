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

## Iteration 7: tool-phase overthinking on multi-hop

Re-ran the 三次饶命 multi-hop question in a fresh session. It reached 10 process
steps and was stopped at 123.9s with no final answer:

- step 1: 2 broad searches, 2.1s;
- step 2: 61.2s / 1672 completion tokens just to emit two `read_chapter` calls;
- step 3: 32.6s / 1023 tokens to emit one more `read_chapter`;
- trace showed English self-debate in the process panel (against the Chinese
  reasoning guidance).

The earlier fixed run of the same question was 38.6s, so this is model variance
plus overlong tool-phase planning. Added a prompt rule: one-sentence tool
intent, at most two tools per turn, no long analysis/English drafts, and
anchor-first multi-hop searching.

A second run with the brevity prompt still over-read: 161.7s, 9 tool calls,
5 reads of chapter 38/39, and an 84.7s / 2335-token planning step. It was
stopped without a final answer. A third run reached the answer in 151.2s:
planning 29.5s, but the first draft was 2845 tokens (ignoring the 1500-char
ask) and a quote retry rewrote it to 1089 chars.

Changes:

- explicit limits are parsed only from clear phrases (`1500 字内`, `用 80 字`,
  `两三句话`); a final answer over 1.2x triggers one combined compression/quote
  retry.
- the prompt treats the number as a strong target, not a mechanical cut: it may
  keep a slight overage to preserve requested items or key evidence.
- after 3 reads the agent nudges “answer if you have enough”; at 5 reads it
  disables tools and forces a final answer.
- the final-answer draft remains provider-bound (28–30 tok/s); length control
  is the main lever left for those turns.

A compact 300-char version (“只列三次，每次一句话”) avoided the long final
answer but exposed two more costs:

- the model chose the `research` subagent and hung past 80s; research is now
  capped at 8 steps / 6 tools / 90s and is removed for ≤400-char requests.
- a spaced pattern “饶 你 性命” returned 3119 broad hits, and the model then
  read the wrong chapters (40/37) and spent 40s/46s planning. The search tool
  now tries the contiguous phrase first: “饶你性命” has 4 hits, “郭靖三次”
  has 1. “帮主 传 黄蓉” still uses the broad AND because the phrase has no hit.

Verification of the compact question after phrase-first search, the ≤400-char
research filter, and the explicit 300-char request:

- 50.8s, 5 LLM calls, 5 tools, 43.96k prompt / 1.30k completion, 274 chars
  (limit 300);
- searches `饶你 饶我性命` (18 hits) and regex
  `饶你三次|三次不死|饶了他` (15 hits); read chapter 38 lines 265–295 and
  60–170; no research, no retries;
- answer correctly places all three in 第37章《从天而降》 and keeps the
  concise three-point structure. Planning steps were 5.5 / 3.9 / 2.3 / 15.7s,
  final answer 23.3s.

This is down from 123–161s stopped runs on the same topic.

The long multi-hop run remained unstable: with search gating and the read
nudge it reached 3 reads, then still spent 44s+ invoking research; a later run
spent 111s / 2866 tokens on the final draft after the 1500-char request, and was
stopped at 165.9s. The safeguards now in place:

- research is off by default (`BOOKFRIEND_ENABLE_RESEARCH=on` opts in);
- main-turn caps lowered 80 steps / 60 tools / 900s -> 12 / 12 / 180s via
  `BOOKFRIEND_MAX_STEPS`, `BOOKFRIEND_MAX_TOOL_CALLS`,
  `BOOKFRIEND_TIME_BUDGET_S`;
- a proposed 1.1x streamed-answer cut was **removed** after review: it can drop
  the third item or the qualifying evidence. Length is enforced by prompt + one
  post-generation compression/quote retry instead.

These need a fresh E2E run; the last long run was stopped during research, not
during the final answer. The compact 300-char run already completed in 50.8s
with 5 tools and no research, which is the target shape.

Post-cap sanity check (黄蓉第一次正式出场，80 字内):

- 17.3s, 5 LLM calls, 4 tools, 73 chars;
- search gate fired after the third search; the model then read one range and
  answered;
- no research, no retry, length limit obeyed.

The app remains healthy after the cap/gating changes; long multi-hop is the
remaining stress case, but now bounded by 12 tools / 180s and the 4096-token
answer cap. The streamed length cut was removed to protect answer completeness.

Final long stress run (1500-char 三次饶命, research off, hard caps):

- 143.3s, 6 LLM calls, 8 tools, 63.6k prompt / 4.4k completion, 931-char answer;
- search gate fired after the two searches in step 2; reads followed; read
  nudge fired at 4 reads; no research;
- final draft 1240 tokens / 48s, quote retry 1224 tokens / 28s, final answer
  931 chars (under 1500), correct three instances with original passages;
- the 180s cap was not reached. This is quality-preserving but still the most
  expensive shape; simple/compact questions are 3–50s.

## Map coverage audit (2026-12-10)

Current `chapter_map.json`: 12 chapters have LLM summaries, 29 still use the
opening-line fallback (most of chapters 3–41). The aligned titles are correct,
but “use the map” on a fallback chapter returns raw opening text.

Added a best-effort completion pass: batches of 8 chapters, first 50 lines each,
24k chars, one ≤40-char summary per chapter. `build_book_map(..., complete_chapters=True)`
is used by the server endpoint.

Rebuild result after adding a 20-line middle sample: ~190s, 41/41 chapters have
summaries (was 12/41). 第14章 now says “六怪赴归云庄……后郭靖倚柱与梅超风相
斗”, not just the opening. A new map question returned in 3.2s. Note: repeating
the exact same map question in the same session reused the previous answer from
history instead of re-querying; a new chapter question queried correctly.

Product decision (2026-12-10): anti-spoiler is **not** a product goal. This is
a post-reading discussion companion; readers expect plot details. The map prompt
restrictions on deaths/culprits/reveals/endings were removed, and the five
manually softened summaries (seq 16/27/35/36/37) were restored. Future map
builds may spoiler freely; map cards remain navigation, not evidence.

## Post-change browser tests (2026-12-10)

After removing anti-spoiler and softening the length rule:

- Map spoiler test: “第26章 新盟旧约，可以剧透，150字内” -> 4.1s, returned
  “梅超风临死重归师门，黄药师持其尸身……”; anti-spoiler removal confirmed.
- 120-char no-tool test: “三次饶欧阳锋的地点” -> 6.1s, 91 chars, all three
  items, 1 LLM call, 0 tools.
- 60-char no-tool test: same question -> 14.0s, 51 chars, all three items;
  model fit without triggering the 1.2x compression retry.
- Direct spoiler test: “直接说杨康怎么死的？可以剧透，100字内” -> 150.3s,
  82 chars, correct 铁枪庙/软猬甲/蛇毒 answer; 5 LLM calls, 4 tools. Quality
  good, but planning time was 44.9s + 86.7s, so tool-phase overthinking is the
  next performance target.

No streamed truncation occurred. The length parser now only reacts to explicit
phrases; the 60/120-char requests were obeyed directly.

Tool-phase budget added after these runs: 45s of continuous reasoning
(`BOOKFRIEND_TOOL_STEP_TIMEOUT_S`) abandons that call, nudges “one tool or
answer”, and after two timeouts disables tools. Browser spot checks:

- 欧阳克之死, new question: 88.8s, 92 chars, 5 LLM / 5 tools; steps were
  14.3 / 21.3 / 12.6 / 35.4s, so the 45s budget did not fire; answer correct.
- 杨康之死, fresh session: 35.1s, correct 100-char answer, 13 process steps;
  no timeout.
- The 45s budget is therefore a backstop for the earlier 45s/87s planning
  pattern, not a universal speedup. Decision logic is unit-tested; the
  exception path needs a deliberately slow run to observe fire.

## Follow-up after the code review (2026-12-10)

- Citation provenance test, quote question: 171.1s, 24 process steps, 11 LLM /
  11 tools, 160-char answer. The 45s reasoning budget fired at step 4 (observed
  “想太久了，先收一下”), then the model eventually read chapter 36.
  Stored citations: 12; the quoted lines are 102–103 in chapter 37, and reloading
  shows `引用 2 · 查过 10` instead of reconstructing from the 4k trace. This
  confirms the 45s backstop and turn-time citation persistence.
- A second 35.9s run answered 174 chars for a 100-char request; `length_retry`
  fired (194 → 174) but one compression pass did not reach 120. The final answer
  kept the requested quote and evidence, which is the intended quality-first
  trade-off, but a short-limit request can still be over. Forced final answers
  now get the same quality pass; that path was not exercised in this run.
- Replacement transaction scripts: save-failure rollback restored raw, memory,
  book.json and fingerprint; success left no staging/backup dirs; same-fingerprint
  replacement preserved profile/book_map; chat-vs-replace lock rejected both
  directions.
- Legacy book fingerprint backfill: the current book had an empty
  `corpus_fingerprint`; `Library.get` now computes and saves it (26422c4d…).
- Post-fix smoke test: “用阅读地图查第26章，可以剧透，100字内” -> 8.1s,
  55 chars, rich spoiler summary; the new turn stored fingerprint `26422c4d…`
  and no citations (map-only).

## Reader-mode Phase 1 (2026-12-10)

- Added a tiny `web/src/lib/surface.ts` mode source: default reader,
  `?lab=1` lab. `App.tsx` passes `labMode` into `ChatView`.
- Reader header now hides the knowledge button, context chip/panel and
  `通用阅读模式` label. Lab keeps the current surface.
- Browser check: default `?lab=0` opened 《射雕英雄传》 with only the title,
  author, chapter count and conversation controls; no knowledge/context chips.
  `?lab=1` showed the existing 库/上下文 controls. Console errors: none.
- Reader turn: “郭靖第一次到张家口遇到谁？只回答一个人名，20字内。” ->
  3.1s, “黄蓉。”, no tools. This only proves the surface switch; the full
  process panel and `原文 · 10 处` audit metadata are still visible and are
  the next reader-mode phases.

## Next iterations

- Docs (README/SCOPE/ARCHITECTURE) now match the 12/12/180 defaults, 24 search
  hits and research-off-by-default scope; keep them in sync with code.
- Decide whether one compression pass is enough: a 100-char request came back at
  174 chars while preserving the quote. Either add a second compression or an
  explicit “为保留引文略超” note; do not truncate.
- Fix archived-knowledge regeneration and filter Journal anchors by fingerprint.
- Extend the turn deadline/cancel to tool execution and provider retry sleep;
  decide whether Web enables verifier/claim check.
- Fix frontend session-load races and failed-turn duplication.
- Spot-check several 41/41 map summaries for invented events; spoilers are
  allowed, but summaries must still be grounded in the sampled text.
- If multi-hop planning still dominates, try a smaller/faster tool-planning
  model and keep the main model for final synthesis.
- Test a much larger book (斗破/都市) for upload, search and read latency.
- Reader mode remaining: compact one-line process status, cap visible citations,
  remove `原文 · N 处` audit text, and hide `新对话 0 轮` / failed turns in the
  session list. Lab mode keeps the full trace and knowledge panel.
