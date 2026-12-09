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

## Next iterations

- Try building the book map and compare tool-call cost.
- Inspect prompt/cache composition and trim duplication if safe.
- Test a cold session (no prior context) and a book with many chapters.
