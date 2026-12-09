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

### Subagent review

Pending.

### Decision after review

Pending.
