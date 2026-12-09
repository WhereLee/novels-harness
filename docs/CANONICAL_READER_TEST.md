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

### Stability and remaining risks

- The last five runs all chose 李萍; the earlier two runs (before the timeout
  and stance-preservation fixes) chose 洪七公+黄蓉 and 江南七怪.  The stance is
  now stable across independent sessions in this sample.
- Run D shows a retry can still add a new quote and cost 20–25s.  The retry
  prompt now forbids introducing new quoted text, and unverified quotes are
  converted to plain text with an inline `（这句我没在原文里核到）` caveat.
- The 45s step budget is now per-step and is disabled only after that step
  starts producing reader-facing content.  A provider call that hangs after
  the first delta still has no hard deadline; this remains a provider-layer
  work item.
- This question is the default browser smoke for all future reader changes.
