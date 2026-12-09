# Reader Mode Iteration Log

Status: active  
Branch: `feat/reader-mode`  
Started: 2026-12-10  
Protocol: implement -> browser/data record -> optimize -> independent subagent
review -> judge feedback -> repeat. Stop only when the subagent feedback becomes
unreasonable or after 10 review cycles.

No pytest is used as acceptance. Evidence comes from real browser clicks,
continuous conversation, backend sessions/Journal and console checks.

---

## Cycle 1 — surface cleanup

### Implemented

- Reader/lab switch: default reader, `?lab=1` lab (`web/src/lib/surface.ts`).
- Reader header hides knowledge, context and mode chips.
- Compact reader process: while running, one status line (current step label);
  after completion, no process panel. Lab keeps the full panel.
- Reader citations: quoted-first, capped at 3; no `查过 N` audit count.
- Citation drawer in reader mode hides the “回答引用 / 本轮查过” audit label.
- Reader sidebar hides zero-message / `新对话` sessions and the profile card.
- Setup banner no longer hardcodes `MIMO_API_KEY`.

### Browser evidence

| Check | Result |
|---|---|
| Default `?lab=0` book header | Only title, author, chapter count; no knowledge/context/mode chips |
| `?lab=1` | Knowledge/context controls still present |
| Reader live status | `在翻书` / `接着看`, one line; no reasoning text in the status |
| Reader completed turn | No process panel; answer + `原文 3 处` (capped) |
| Citation drawer | 3 entries, chapter/line labels, reader mode hides audit kind |
| Session sidebar | No `新对话 0 轮`; zero-message sessions hidden |
| Console errors | none |
| Lab `?lab=1` | Full `过程 16 步 · 53.6s`, `原文 · 12 处`, `新对话 0 轮` visible; citation drawer shows all 12 and the audit labels |

Concrete reader turn:

- Question: “用一句原文说明黄蓉第一次出场时的样子，50字内。”
- Turn: `58af425bd3ff`, status `ok`, 53.6s, 16 process steps, 12 stored
  citations, 60-char answer.
- Visible: `原文 3 处`; drawer showed 3 entries (chapter 7 lines 3/85/87).
- Live status was `在翻书`, then `接着看`; no expandable process panel after
  completion.

### Issues found in the same run

1. **Streaming preamble leak**: while the model was planning a tool call, the
   assistant body briefly showed “我先定位黄蓉第一次出场的章节。我读第06章
   开头，定位黄蓉出场原文。” The final answer did not include it, but the
   reader still saw internal planning text during streaming. This is a
   reader-surface violation; investigate whether to suppress answer deltas
   until the first tool phase or clear a preamble when a tool call arrives.
2. **Quote request not actually quoted**: the answer was a paraphrase ending in
   “（转述，原句待核）”, even though the question asked for one original
   sentence. The stored citations included chapter 7/8 reads, but the visible
   answer did not contain a verified quote. This is a quality/evidence issue,
   not a layout issue.
3. **Chapter label risk**: the answer says “第07章张家口”; the read evidence
   spans chapters 7 and 8. Verify chapter identity and quote localization before
   treating the answer as grounded.
4. **Latency**: 53.6s for a short quote request is above the conversational
   target. 16 steps and 12 stored citations suggest over-reading; check whether
   the reader-quality path can answer with fewer reads.

### Candidate fixes before the next review

- **Suppress tool preambles in the reader stream.** The final answer is clean,
  but the streaming body can show planning text before a tool call. Candidate:
  emit a `delta_reset` when a thinking step ends with “要查：…”, and add a
  prompt rule that tool-call turns must not write reader-facing prose first.
- **Honor explicit quote requests.** If the question asks for 原文/原句/引用,
  require a verified quoted span from `read_chapter`; a paraphrase ending in
  “转述，原句待核” is not an acceptable substitute. Candidate: detect the
  request, require at least one quoted span, and retry with a read instruction
  if absent.
- **Rank citations by answer relevance.** Current storage takes the first 12
  observed spans (`quoted + read + search`), so a broad early search can push
  the actually relevant search hit out of the panel. Candidate: rank spans by
  normalized n-gram overlap with the final answer and chapter/title mentions,
  keep quoted first, then select a bounded display set. This is a pure function
  in `evidence.py` and should be shared by Agent and server fallback.
- **Reduce over-reading for short questions.** The 53.6s turn used 8 LLM calls
  and 7 tools for a one-sentence request. Check whether search hits already
  contain enough context to answer/quote, and whether `read_chapter` should be
  called around hit lines rather than chapter starts.

### Cycle 2 optimization — quote fidelity and citation ranking

Implemented after the cycle-1 findings:

- **Quote request enforcement**: `_wants_quote(question)` detects explicit
  原文/原句/引用/摘录 requests. If the first answer has no quoted span, the
  Agent retries once with a `read_chapter` instruction; if it still cannot
  quote, it appends an honest “没找到可直接引用的原句” note instead of
  presenting a paraphrase as a quote.
- **Prompt rules**: tool-call turns must not write reader-facing preambles
  (“我先查/我先定位”); explicit quote requests must use `read_chapter`, not a
  truncated `search_text` hit.
- **Provisional stream reset**: the server emits `delta_reset` when a new LLM
  turn starts after any streamed delta, and the reader clears the provisional
  body. This covers tool preambles and length/quote retries; the final LLM turn
  is never reset.
- **Citation ranking**: `rank_spans_for_answer` puts quoted spans first, then
  ranks read/search spans by character n-gram overlap with the answer (plus
  chapter/title mention). Agent and server fallback share this function.
- **Ellipsis quote localization**: `mark_quoted` splits quotes on `……/…/...`
  and localizes each part; `_quoted_line_spans` now picks the smallest line
  range instead of every range that contains the quote.

Browser evidence after restart:

| Check | Result |
|---|---|
| Quote turn | 42.9s, 6 LLM calls, 5 tools, 53-char answer |
| Answer | `“头上歪戴着一顶黑黝黝的破皮帽，脸上手上全是黑煤，早已瞧不出本来面目……眼珠漆黑，甚是灵动。”（第07章）` |
| Length retry | fired at 335 chars, final 53 chars; no truncation |
| Top citation | `quoted` chapter 8 (display 第07章), line 89, exact quoted line |
| Reader button | `引用 1 处`; drawer opens at the quoted line |
| Console errors | none |
| Live body samples | only status text (`在翻书/接着看`); no planning preamble observed |

Comparison with cycle 1: the previous run paraphrased and ended with
“转述，原句待核” at 53.6s; this run produced a verified quote at 42.9s and the
top citation is the actual quoted line. Remaining cost is still 6 LLM / 5 tool
calls; the length retry accounts for two extra LLM calls.

### Cycle 2b — forced answers and chapter labels

Additional observations and fixes:

- **Forced-answer test**: “引用一句原文说明杨康是怎么死的，100字内，可以剧透。”
  -> 166.3s, 9 LLM / 8 tools, 111 chars, top citation `quoted` section 37
  (display `第36章 大军西征`, line 59). The quote is faithful to the uploaded
  corpus, including the corpus’s “软谓甲” spelling; this is source data, not a
  model typo. The answer nevertheless called it “第37章” — the internal section
  index — while the display title is 第36章. Fixed by telling the model to use
  the tool-returned `title`, not the `chapter` parameter.
- **Forced quality post-check**: `enforce_answer_quality` now re-checks the
  rewritten answer, marks any remaining unverified quotes, and appends an
  honest “没找到可直接引用的原句” note for explicit quote requests. This closes
  the path where a forced retry could still return an unverified quote.
- **Simple reader turn**: “郭靖第一次到张家口遇到谁？只回答一个人名，20字内。”
  -> 4.0s, “黄蓉”, 3 citations. No process panel.
- **Chapter label turn**: “《大军西征》是第几章？只回答章节标题，20字内。”
  -> 4.1s, “第36章 大军西征”. Correct display title.

Remaining quality risks:

1. The forced answer took 166s for a 100-char quote request, with 9 LLM calls
   and 8 tools. The 180s turn budget is close; the forced path needs a cheaper
   evidence/answer strategy or a tighter tool gate for simple quote requests.
2. The corpus contains source typos (e.g. “软谓甲”); the reader should not
   “fix” them inside quotes. The answer correctly quoted the upload, but the
   explanation used the common “软猬甲”; decide whether to show a source-note.
3. The chapter display fix was verified on a title question, not yet on a
   long quote answer; re-test when touching this path.

### Subagent review

Pending.

### Decision after review

Pending.
