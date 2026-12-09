# Reader Mode Reset

Status: proposed, not implemented. Branch: `feat/reader-mode`.
Implementation plan: `docs/READER_MODE_PLAN.md`.

## Source requirement

Recovered from the original conversation:

> 这个项目面向的是对某本小说很感兴趣、甚至精读的读者，这区别于一目十行；需要一个能陪用户讨论的书友。最主要的是基于小说原文高质量回答问题，质量优先；其余一切都是在质量优先的前提下，针对性能和成本做优化。没用的就删掉，不要留着备用。目标是一个成熟的网站项目。

The default product is not a knowledge-management or evaluation dashboard. It is
a private reading room: **open a book, talk to a book friend, see the original
text when needed.**

## User-perspective review

Walking through the current UI as a reader who does not know the codebase:

1. The shelf is clear (“把一本书放进来”), but opening a book immediately shows
   `知识 库`, `上下文 1%` and `通用阅读模式`. None of these words explain
   themselves or help a reader ask a question.
2. Opening the knowledge drawer exposes `Wiki / 策略（实验）/ 探针 / 报告`, plus
   `建阅读地图 / 整理这本书 / 评估策略 / 跑回归`. This is an AI evaluation
   console, not a reading companion.
3. While asking a simple question, the process panel can show 9–24 steps, tool
   names, token/usage details and the model's inner English debate. The reader
   wants “正在查原文”, not the model's working notes.
4. A direct question (“杨康怎么死的”) took 171s once; another took 35s. Even when
   the answer is correct, the pace breaks the feeling of talking with a book
   friend.
5. Citation metadata reads `引用 2 · 查过 10` or `原文 · 12 处`. A reader needs
   1–3 key passages, not an audit log.
6. The session sidebar is full of `新对话 0 轮`, failed/cancelled turns and test
   questions. The room feels like a development environment.

The underlying quality work (grounding, citations, transaction safety, bounded
tool loops) is valuable, but it should be invisible. The product drift is on the
**surface and pace**, not in the evidence engine.

## Default reader surface

Keep:

- bookshelf / upload / open book;
- one chat column with a clear title and author;
- streaming answer, one-line status while tools run;
- at most 3 quoted citations per answer, clickable to the original;
- a compact session list named by the conversation, not `新对话 0 轮`.

Hide or remove from the default surface:

- `知识库` button and its tabs: 概览 / Wiki / 策略（实验）/ 探针 / 报告;
- 建阅读地图 / 整理这本书 / 评估策略 / 跑回归;
- `上下文 1%`, `通用阅读模式`, token counts and provider/protocol labels;
- 9/24-step process panels, tool names, and model inner reasoning;
- `引用 2 · 查过 10` audit-style metadata; show `引用 2` plus an optional
  “查看查过” expansion;
- failed/cancelled turns in the sidebar by default.

## Lab surface

Keep the existing tools behind an explicit lab/dev entry (env flag or hidden
route), not in the reader path:

- Wiki/prior/probe/evaluation/librarian;
- book-map build and knowledge reports;
- full process/reasoning trace;
- research subagent controls.

If a lab feature cannot demonstrate an improvement in real reader answers, it
should be deleted rather than kept as a default product surface.

## UX rules

1. A simple factual question should feel conversational; target under ~20s.
   Complex multi-hop may take longer, but the reader sees only a quiet status.
2. Do not expose the model's planning, English self-debate, or tool
   bookkeeping by default.
3. Citations are evidence, not an audit log: cap visible quotes at 3 and group
   them by chapter.
4. No unexplained percentages, modes, or internal terms.
5. The reader can always stop the turn; cancellation/error turns should not
   clutter the conversation list.

## What to keep from the engine

The backend quality work remains valuable but should stay invisible:

- transactional corpus replacement and book-level work lock;
- turn-time citation provenance and cross-line line mapping;
- corpus fingerprints and stale-citation handling;
- bounded tool loop, tool-phase timeout, quote/length quality retries;
- 41/41 map coverage and search improvements.

These are reliability, not reader-facing features.

## Acceptance criteria

- Upload/open one book, ask five real questions; no lab UI appears.
- Answers remain grounded in the original text; citations open the right lines.
- Simple questions complete in a conversational time; no internal reasoning is
  shown by default.
- Session list has no `新对话 0 轮` or test/failed-turn noise.
- Lab mode is reachable only when explicitly enabled and does not affect the
  default build.

## Implementation order

1. Add a frontend reader/lab surface switch (default reader).
2. Hide the knowledge dashboard, context badge, mode label and experimental
   controls.
3. Collapse the process panel to a one-line status in reader mode.
4. Cap reader citations at 3 with a “查看查过” expansion.
5. Clean session naming and hide failed/cancelled turns.
6. Browser test the full reader journey; then measure latency/cost.
