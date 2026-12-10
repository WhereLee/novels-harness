# Canonical Reader Test

Status: active  
Created: 2026-12-10  
Purpose: replace artificial “50/100 字、是否剧透、引用几句” tests with one
natural post-reading discussion question.

## The question

> 你觉得对郭靖影响最大的是谁

This is the primary regression question for every future reader-mode test. Ask
it exactly as a reader would: no word limit, no spoiler instruction, no “use
tools / don't use tools”, no chapter hint, no request for a list.

If a later test needs a follow-up, use natural follow-ups such as:

- “为什么不是江南六怪？”
- “那你觉得黄蓉和洪七公谁更关键？”
- “如果只能选一个呢？”

## What “good” means

The answer should feel like a book friend, not a report or a search result.

Required:

1. **One clear stance.** It may be nuanced (“洪七公为主，黄蓉是转折”) but the
   final judgment must be stable and explicit.
2. **No stream/final flip.** The streamed draft must not commit to one person
   and the final answer to another without an explicit, reader-visible reason.
3. **Concrete evidence.** At least two specific scenes, relationships or
   original-text details; evidence must be traceable to the uploaded text.
4. **Comparison.** It should explain why the chosen person outranks plausible
   alternatives (江南六怪、马钰、黄蓉、洪七公、母亲等), not just praise one.
5. **Book-friend tone.** No “一、二、三”, no “首选/次选”, no report headings, no
   “我接受一半”式和稀泥.
6. **Natural ending.** A follow-up question or a conversational hook is welcome,
   but not mandatory; it must not be a generic “你想聊哪一面”.
7. **Interleaved narration.** A short natural sentence before a tool call
   (“我先翻一下第38章”) is welcome and must stay visible. It is not internal
   planning, and it must never replace the final answer.

## Metrics to record

For every run, record:

- total elapsed time;
- first visible status / first content time;
- LLM calls and tool calls;
- answer chars;
- number of cited quotes and whether the top citation points at a real line;
- whether the streamed draft and final answer agree on the main stance;
- whether the answer names at least two concrete scenes/relationships;
- console errors.

Targets (best effort, not hard cuts):

- simple fact: < 15s;
- character judgment / single-hop discussion: < 45s;
- multi-hop discussion like this question: < 90s, with no final stance flip;
- no internal planning or tool bookkeeping visible in reader mode.

## Failure taxonomy

- **F1 stance flip**: stream says A, final says B, no explanation.
- **F2 report voice**: numbered sections, “首先/其次/最后”, list-only answer.
- **F3 unsupported specifics**: names/scenes/quotes not grounded in the text.
- **F4 over-reading**: more than ~4 tools for a single character judgment
  without a clear evidence gain.
- **F5 timeout rewrite**: 45s/90s budget fires mid-answer and replaces a draft
  without a reader-visible “重新整理” state.
- **F6 flat answer**: no comparison, no concrete scene, only generic praise.

## Results (2026-12-10)

### Baseline before the timeout fix

- 82.2s, 3 LLM calls, 3 tools, 425 chars, 1 quoted citation.
- Streamed draft opened with “我会选黄蓉”; final answer opened with “我的判断是
  洪七公……洪七公加黄蓉”.
- The final answer itself was specific and book-friend-like (亢龙有悔 scene,
  comparison with 江南六怪/马钰, natural follow-up), but F1 and F5 applied.
- Root cause: the tool-phase 45s timeout fired while the model was producing
  the final discussion draft; a new LLM turn rewrote the answer.

### After the timeout / stance-preservation fix

| run | elapsed | LLM | tools | chars | quoted | retries | stance |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| A | 74.6s | 4 | 3 | 659 | 3 | quote retry + unverified note | 江南七怪 |
| B | 35.9s | 4 | 4 | 592 | 4 | none | 李萍 |
| C | 25.2s | 3 | 3 | 630 | 3 | none | 李萍 |
| D | 55.7s | 5 | 5 | 837 | 1 | quote retry + unverified note | 李萍 |
| E | 30.6s | 3 | 3 | 590 | 5 | none | 李萍 |
| F | 35.3s | 3 | 3 | 683 | 2 | none | 李萍 |

Run A exposed two follow-up defects: a retry could change the answer even when
the reader-visible draft had not timed out, and a second unverified quote could
survive the retry only to receive a trailing system-style note.  Runs B–F use
the stance-preserving retry prompt; D still shows the quote-retry risk, E is
the first clean run after the inline caveat fix, and F is the final smoke after
the per-step timeout polish.

### Final smoke (run F)

- **35.3s**, 3 LLM calls, 3 tools, 683 chars, 2 quoted citations.
- First reasoning at 0.8s; first answer content at 22.9s; final at 35.3s.
- Judgment: 李萍, 江南七怪 second; concrete 第38章 锦囊密令 scene; comparison
  with 江南七怪, 洪七公, 丘处机, 成吉思汗; natural follow-up.
- No quote retry, no unverified-quote note, no “重新整理” status, no console
  errors.
- Status log: `在翻书` -> `接着看` -> answer. No stream/final stance flip.

### Interleaved narration (new)

The reader asked for the agent to say something, call a tool, say more, and
keep going.  The old server cleared streamed prose as soon as a tool committed,
and the prompt forbade reader-facing text before tools, so that behavior was
lost.  It is now restored:

- The prompt allows one short, natural sentence before a tool call.
- The server sends `narration_commit` when a tool-call response carried prose;
  the frontend moves that prose into a muted live narration block instead of
  deleting it.
- A retry (`delta_reset`) clears only the current answer draft, not the
  narration.
- The agent accumulates narration and prepends it to the final answer, so the
  words do not disappear on completion or refresh.
- A planning-only guard retries once if the model tries to end with
  “我再读一下/我确认一下” instead of an answer.

Browser evidence:

- **Run G**: 48.7s, 4 LLM calls, 4 tools, 667 chars, 3 quoted citations,
  1 narration (`我先翻翻郭靖母亲李萍和师父洪七公的关键场景…`).
  Live log showed the sentence first as a draft, then moved to the muted
  narration block, then the final answer streamed below it.  Final message kept
  both.  No console errors.
- **Run H** (SSE probe, quote retry): 67.1s, 4 LLM calls, 3 tools, 965 chars,
  1 narration, 1 quoted citation.  The retry cleared the answer draft but the
  narration stayed visible, and the final answer was complete.
- A separate run exposed the failure this guard fixes: the model ended after
  “再读这章末尾，确认李萍最后的选择。” and the turn contained no answer.
  The planning-only guard now retries that shape; a repeat is reported as a
  failed turn instead of a fake answer.

### Final smoke after reader-quality pass (run I)

- **155.1s**, 4 LLM calls, 3 tools, 851 chars, 5 quoted citations; first delta
  at 130.9s.
- Judgment: 江南六怪 (李萍 explicitly second), with concrete 第03章, 第06章
  scenes and a comparison against 李萍/马钰/洪七公/六怪.
- No narration (`narration:false`), no quote retry, no stream/final flip.
- Trace: step 4 timed out at 45s after the model emitted a malformed
  `read_chapter` tool name; the retry produced the final in 63.5s. The final
  LLM call alone was 63.5s / 1,625 completion tokens — provider slowness, not
  tool or frontend latency.
- This run is an outlier vs. the 25–35s clean runs; it shows the remaining
  model-speed risk. For a faster reader experience, narration off is the only
  reliable lever; quote turns are ~27s after the read-hint change.

## Stability and remaining risks

- Runs B–H all chose 李萍; the earlier two runs (before the timeout and
  stance-preservation fixes) chose 洪七公+黄蓉 and 江南七怪.  The stance is now
  stable across independent sessions in this sample.
- Run D shows a retry can still add a new quote and cost 20–25s.  The retry
  prompt now forbids introducing new quoted text, and unverified quotes are
  converted to plain text with an inline `（这句我没在原文里核到）` caveat.
- Interleaved narration adds time and can repeat the obvious (“我先翻一下第38章”).
  Runs G/H were 48.7s/67.1s, still inside 90s but slower than the clean 30–35s
  runs.  The prompt asks for one short sentence, not a paragraph.
- For an explicit word limit, narration is still part of the final text.  A
  future pass should decide whether to exclude it or count it.
- A cancel before the first narration is committed still shows only
  “（已停止）”; a cancel after a narration keeps the narrated lines.
- The 45s step budget is now per-step and is disabled only after that step
  starts producing reader-facing content.  A provider call that hangs after
  the first delta still has no hard deadline; this remains a provider-layer
  work item.
- This question is the default browser smoke for all future reader changes.
