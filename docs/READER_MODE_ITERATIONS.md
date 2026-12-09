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
- Visible: `原文 3 处`; the drawer showed the first 3 stored citations
  (`7:1`, `8:1`, `8:81`), which did not correspond to the actual quote line.
  This was the evidence for the later quoted-only reader rule and
  answer-relevance ranking.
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

## Cycle 2 — quote fidelity and citation ranking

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

## Cycle 2b — forced answers and chapter labels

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

## Independent subagent review #1

The reviewer read the working tree around `fa1d22a` (before the later quote,
cycle, and stale-state fixes), without modifying code and without pytest. It
raised three P0s, five P1s and four P2s. Its strongest points:

- Reader citations still fell back to read/search ranges and could look like
  evidence even when they were not the answer’s quoted line.
- Explicit quote requests were not enforced uniformly (normal/forced/no-tool
  paths differed); any quoted text could satisfy the guard.
- Replacing the corpus left old turns and Journal anchors in the model history.
- Tool-phase content could stay visible until the next LLM turn, and a cancelled
  turn could persist a planning preamble as its answer.
- Same-fingerprint replacement wiped `memory/characters.json` and
  `memory/scenes.json`, which would make `BookMap` rebuild from empty cards.
- Tool budget was checked after a batch, not per call; the step timeout did not
  watch content deltas.
- The initial session load could open a session hidden from the reader sidebar;
  empty sessions accumulated; cancelled first turns disappeared or kept
  `pending_ask`.
- Reader/lab was only a query parameter; lab code remained in the reader bundle.
- Citation caps and quality gates were duplicated in several layers.
- `loadSession` still lacked a stale-response guard; `stale_corpus` was not in
  the frontend contract; `cancelSession` ignored non-2xx.

### Judgment

Accepted and fixed in this cycle:

- Reader now shows only verified `quoted` citations; when there are observed
  read/search spans but no quote, it shows “本轮未引用原句”. This is a direct
  trust improvement and matches the product rule “引用是证据，不是审计日志”.
- Quote requests now distinguish “no quote” from “unverified quote”, do not
  demand `read_chapter` when tools are disabled, and forced final answers get a
  residual check + honest fallback note.
- `SessionStore.messages` filters by corpus fingerprint (with a meta fallback);
  Journal anchors filter the same way; `stale_corpus` is typed and the reader
  shows “这条回答基于旧正文”.
- Same-fingerprint replacement now preserves `memory/`; a standalone script
  confirmed characters/scenes survive.
- Per-call tool budget enforcement; `delta_cb` now checks the tool-phase step
  timeout; `delta_reset` fires on tool decision and on the next LLM turn.
- Cancel persists a clean “（已停止）” turn, updates title/message_count and
  clears `pending_ask`.
- Initial session selection prefers a real conversation; `loadSession` has a
  generation guard; `cancelSession` checks non-2xx; citation drawer uses the
  citation `end` line when present.
- `rank_spans_for_answer` now reads chapter numbers from `title`, not the
  internal section index.

Accepted but deferred (not unreasonable, just later):

- Forking a new session on corpus replacement instead of filtering stale turns.
  The current choice is filtering + visible stale marker; fork semantics need a
  product decision.
- Wiring `AnswerVerifier`/`ClaimChecker` into the Web path. It is a real quality
  gap, but it changes latency/cost and needs its own budgeted design.
- Build-time lab separation and code splitting; runtime `?lab=1` is acceptable
  for single-user local deployment for now.
- Splitting `agent.py` / `server.py` and unifying quality gates into one
  `FinalAnswerPolicy`. Valid structural debt; do it as a focused refactor after
  the reader path stabilizes.
- Adding unit tests for the new guards. The user’s acceptance rule is browser +
  backend evidence; we used standalone scripts for the pure functions and will
  keep pytest out of the acceptance loop.

No feedback was judged “unreasonable” in this review. The main disagreement is
priority, not direction: the reviewer would fix session/replacement semantics
before more surface polish; this cycle did both, but kept the fork decision
open.

### Decision after review

Continue. The next cycle should verify the fixes end-to-end, then call a second
independent review. Remaining P0/P1 items from review #1: stale-history behavior
under a real replacement, claim/verifier wiring, lab bundle boundary, and the
duplicated final-answer policy.

## Cycle 3 — review fixes and verification

Browser evidence:

- **Reader no-quote turn**: “郭靖第一次到张家口遇到谁？只回答一个人名，20字内。”
  -> 4.0s, “黄蓉”, and a muted `本轮未引用原句` instead of a misleading
  `原文 N 处`.
- **Reader quoted turn**: the stored Yang Kang answer still shows `引用 1 处`;
  the drawer opens the quoted line. Old answers are not regenerated, so this
  turn still says “第37章” (pre-prompt-fix); new turns use the display title.
- **Cancel**: started a quote turn, clicked stop after 1.2s. Stored turn is
  `status=cancelled`, `answer="（已停止）"`, 2 process steps, title updated to
  the question, `message_count=1`, `pending_ask=null`. The reader shows
  “（已停止）” and a retry action; the cancelled session is visible in the
  sidebar with its question title.
- **Initial session choice / race**: opening the book selects a real
  conversation, not a hidden empty session. Two rapid session clicks ended on
  the second clicked session (load-generation guard).
- **New quote turn after the review fixes**: “引用一句原文说明杨康是怎么死的，
  100字内，可以剧透。” -> 86.3s, 10 LLM / 8 tools, 145 chars, top citation
  `quoted` section 37 (`第36章 大军西征`, line 81). The answer now says
  “第36章《大军西征》”, not the internal “第37章”. `forced_quality_retry`
  fired at 156 chars and the final answer explains “为保留完整证据略超字数”;
  reader shows `引用 1 处`.
- **Stale-corpus UI (simulated)**: copied a session log, changed one turn’s
  `corpus_fingerprint` to `stale-test`, reloaded the reader session -> the
  answer showed “这条回答基于旧正文，替换后仅作历史保留。” and its citations
  were hidden. Restored the original log afterwards.
- **Value question**: “评价一下黄药师，先给判断，100字内。” -> 33.1s,
  3 LLM / 1 tool, 150 chars. It used two short quotes (“性子本爱迁怒旁人”,
  “目中无人，不屑分辩”) but the old reader rule treated them as no quote
  because citation anchoring required 12+ chars. Added a citation-only 8-char
  floor: `extract_quoted_texts(..., min_len=8)` now anchors short exact phrases
  for the drawer, while the explicit “give me a full original sentence” guard
  still requires 12+ chars.
- **Value question, second run**: 8.5s, 1 LLM, 0 tools, 82 chars, 0 citations.
  It gave a stance without evidence lookup. This is acceptable for a pure value
  layer, but a specific claim such as “为女儿声誉可翻脸江湖” is still an
  unverified factual assertion; keep this as a quality risk.
- **New-conversation lifecycle**: reader had 26 session rows and zero
  `0 轮` rows; clicking 新对话 kept 26 rows (the empty backend session stayed
  hidden); after the first answer it became 27 rows and the new row was titled
  “郭靖第一次到张家口遇到谁？……”. This validates the create-then-hide flow.
- **Reader network**: reader session load made 0 `/context` requests; lab mode
  made 1. The context panel is lab-only now, not just visually hidden.
- **Console errors**: none.
- **Static checks**: `ruff check src/bookfriend web/src` passes with no unused
  imports; session append now fsyncs and the Journal truncation flag uses `>`
  instead of `>=`.

Standalone scripts (not pytest):

- Same-fingerprint replacement: `fingerprint_same=True`,
  `characters_preserved=True`, `scenes_preserved=True`.
- Stale history: `messages(corpus_fingerprint="new")` returned only the new
  turn; the old-fingerprint turn was excluded.

Not yet browser-verified:

- A real `POST /replace` followed by opening an old session (the stale note was
  verified by simulating an old fingerprint, not by replacing the live corpus).
- Full reader journey (open -> ask five types -> citation -> refresh -> cancel
  -> retry -> lab -> reload).

## Independent subagent review #2

The second reviewer read the post-cycle-3 tree and raised two P0s, four P1s and
five P2s. Its core points:

- **P0-1 no-tool factual answers have no visible evidence state.** A model can
  answer “郭靖在张家口遇到黄蓉” from memory with zero citations, and the reader
  cannot distinguish it from a checked answer.
- **P0-2 quoted evidence is not strict enough.** `_QUOTE_RE` misses `『』`;
  `_unverified_quotes` concatenated all observed spans, so fragments from
  different chapters could look like one verified quote; `mark_quoted` could
  label a whole search snippet quoted from an 8-char fragment; `quote_hash` was
  generated but never used to revalidate; line-number prefixes could break
  cross-line quotes.
- **P1-1 missing fingerprint is inconsistent.** `SessionStore.messages` excluded
  turns with no fingerprint, while `_turn_is_stale` treated them as current.
  Old sessions could show citations while the model saw no history.
- **P1-2 stale state still injected.** `_last_answer`/`_last_tools` were not
  fingerprint-filtered (fixed after the reviewer’s snapshot).
- **P1-3 cancel/stream inconsistency.** The client froze the streamed preamble
  as the cancelled answer while the server stored “（已停止）”; the client
  restored `pendingAsk` while the server cleared it; `streamMessage` did not
  require a terminal event.
- **P1-4 Web path still lacks verifier/claim check.**
- **P2-1 forced/verifier rewrites can replace a streamed answer without a
  `final_replace`/`delta_reset`.**
- **P2-2 `get_session.messages` was unfiltered while `/context` used filtered
  messages.**
- **P2-3 real old sessions with title “新对话” were hidden by the reader.**
- **P2-4 final-answer/evidence policy is duplicated across modules.**
- **P2-5 citation drawer shows a context window, not an exact quote range;**
  `uniqueCitations` deduped only by chapter/line.

### Judgment

Accepted and fixed in cycle 4:

- Added a reader evidence note based on `usage.tool_calls`: a completed answer
  with zero tool calls now shows `本轮未查原文`. This is transparent without
  blocking value judgments.
- Quote extraction now covers `『』`; continuous quotes must be contained in a
  single observed span (ellipsis-separated composite quotes may use multiple
  spans); line-number prefixes are stripped before matching; `min_len=8` is used
  only for citation anchoring, while the “user asked for a full original
  sentence” guard still requires 12+.
- Missing fingerprint now means stale when the book has a current fingerprint;
  `get_session.messages` uses the same fingerprint filter as `/context` and
  `send_message`.
- `_last_answer`/`_last_tools` now filter by fingerprint (this landed just after
  the reviewer’s snapshot; both paths are now consistent).
- Cancel now stores a clean “（已停止）” turn, preserves `pending_ask` on the
  server, clears local session state, updates title/message_count locally after
  the cancel succeeds, and `streamMessage` throws if no terminal event arrives.
- Reader session filtering now uses `message_count > 0` only; old real sessions
  with a “新对话” title show as “旧对话” instead of disappearing.
- `uniqueCitations` keys include `end` and `quote_hash`/text prefix, so two
  different quotes on the same line are not collapsed.

Accepted but deferred:

- A full `EvidenceEnvelope` with per-quote `verified/recalled/unverified` state
  and exact `(chapter,start,end)`, plus `quote_hash` revalidation against the
  current corpus. This is the right next structural step; it is larger than the
  current cycle.
- Visible status for `recalled` quotes (quotes real in the full book but not read
  this turn). The reader currently shows no quote or only verified quotes, but
  a recalled quote inside a mixed answer is not separately labeled.
- Web verifier/claim check and a `final_replace` event for post-stream rewrites.
- `FinalAnswerPolicy` unification and lab build-time separation.
- Exact-range citation drawer (window is still shown; `end` is now passed).

Cycle 4 browser evidence:

- Reader old-session list: 34 rows, 7 “旧对话” rows, 0 `0 轮` rows.
- No-tool value answer: `评价一下黄药师…` -> `本轮未查原文` visible.
- Tool answer without quoted span: `郭靖第一次到张家口遇到谁…` -> `本轮未引用原句`, not `原文 N 处`.
- Cancel: local sidebar row appeared immediately with the question title;
  conversation showed `（已停止）`; server persisted `answer="（已停止）"`,
  `message_count=1`, `pending_ask=null`.
- Normal turn after the terminal-event check: 2.8s, “黄蓉”, no
  “连接中断” error, no console errors.

Remaining quality risk after review #2: no-tool factual answers are now labeled,
not blocked; the system still relies on the model to choose tools for factual
claims. The next structural fix is the evidence envelope/claim check, not more
surface polish.

## Cycle 5 — evidence labels and quote hardening

Implemented after review #2:

- Reader now shows `本轮未查原文` for completed answers whose stored
  `usage.tool_calls` is exactly 0. Legacy turns with no usage data are left
  unlabeled instead of being falsely marked.
- Reader continues to show `本轮未引用原句` only when there are observed
  citations but no verified quoted span.
- Quote extraction covers `『』`; continuous quotes must be contained in one
  observed read span, while ellipsis-separated quotes may use multiple spans;
  `read_chapter` line-number prefixes are stripped before matching.
- Citation anchoring can use 8+ character quotes, but the explicit “give me a
  full original sentence” guard still requires 12+.
- Missing fingerprint now means stale when the book has a current fingerprint;
  `get_session.messages`, `/context`, and `send_message` use the same filter.
- `_last_answer`/`_last_tools` ignore stale turns, so old `ai_last_stance` no
  longer leaks into new answers.
- Cancel: client shows `（已停止）`, immediately adds the question title to the
  local sidebar, server stores `answer="（已停止）"`, preserves `pending_ask`,
  and clears stale pending asks on corpus replacement.
- `streamMessage` throws if the stream ends without `done/cancelled/error`.
- Old real sessions with title `新对话` now appear as `旧对话`; zero-message
  sessions remain hidden.
- Citation drawer checks the stored citation text against the current fetched
  window and shows “引用与当前正文不一致，可能来自旧正文” on mismatch.
- `uniqueCitations` dedupes by chapter/line/end/quote_hash, not chapter/line
  alone.

Browser evidence:

- 34 reader session rows, 7 `旧对话`, 0 `0 轮`.
- No-tool value answer -> `本轮未查原文`.
- Tool answer without a quoted span -> `本轮未引用原句`.
- Cancel -> local sidebar row + `（已停止）` immediately; server persisted 1
  turn and cleared pending ask.
- Normal turn after terminal-event check -> 2.8s, “黄蓉”, no console errors.
- Citation drawer opened a quoted line without a false mismatch. A simulated
  stale citation text was then injected into the session log; reopening the
  drawer showed “引用与当前正文不一致，可能来自旧正文。” and the log was
  restored afterwards.

Deferred for the next cycle: full evidence envelope with per-quote status,
quote_hash revalidation against the whole corpus, Web verifier/claim check,
`final_replace` for post-stream rewrites, exact-range highlighting, and the
`FinalAnswerPolicy`/lab bundle refactor.

## Independent subagent review #3

The third reviewer (two independent agents returned similar results) found no
P0 data-loss issue. Its P1/P2 points:

- ReaderProfile legacy `overlay/boundaries/angles` could still be injected from
  `BookProfile` after the user removed them from the reader profile.
- Replacing the corpus left old `pending_ask`; old sessions could continue with
  new history but old pending state.
- Cancelled turns polluted `_last_answer` and Journal anchors; cancelled
  citations were still stored.
- The frontend stop path could double-increment `message_count` or accept a
  buffered `done` after abort.
- Reader “本轮未引用原句” conflicted with backend recalled-quote preservation.
- Missing-fingerprint sessions are now all stale (a deliberate safety choice,
  but old current history can be hidden).
- Delete/send TOCTOU, corrupt `ReaderProfile` fields, empty/cancelled session
  accumulation, async profile not refreshing the UI, lab bundle boundary, and
  duplicated note/quote logic.

### Judgment

Accepted and fixed:

- `BookFriendAgent._system_prompt` now excludes reader notes from `BookProfile`
  whenever a `ReaderProfile` exists; reader preferences have one source.
- `replace_book` clears stale `pending_ask` on changed corpora.
- Cancelled turns are skipped by `_last_answer`/`_last_tools`, their citations
  are cleared, and Journal digest/anchors skip cancelled/error entries.
- The stop path ignores buffered terminal events after abort and does not
  increment local counts when there is no active turn.
- `ReaderProfile` version parsing and `from_dict` corruption degrade to a
  default profile instead of 500.
- The reader note is suppressed when the answer already says “按记忆保留”.

Deferred (valid but not current-cycle priorities):

- Delete/send TOCTOU and empty-session cleanup.
- Async profile version refresh in the UI.
- Lab build-time boundary and bundle split.
- FinalAnswerPolicy/evidence-envelope unification.
- A migration policy for missing fingerprints; current choice is conservative
  stale, which can hide old current history.

Verification:

- `ReaderProfile.from_dict({"version": "bad", "preferences": "x"})` returns
  version 1 and an empty list.
- `_last_answer` skips a trailing cancelled turn and returns the previous
  successful answer; `_last_tools` returns `[]` for the cancelled tail.
- Normal reader turn after the abort guard: 2.8s, “黄蓉”, no console errors.
- Citation mismatch and stale-corpus checks remain green from cycle 5.
- Cancelled-only sessions are now hidden from the reader: 36 rows before the
  stop, 36 rows after; the conversation shows `（已停止）`. A session appears
  only after a successful answered turn (`answered_count > 0`).

## Cycle 6b — observed-span warnings and authoritative cancel

Two more review points were fixed:

- `QuestionResult` now stores `observed_spans`; `done` and `get_session` expose
  it. The reader shows `本轮未查原文` when `observed_spans === 0`, not when
  `tool_calls === 0`. A failed read or a web-only lookup therefore still gets
  the warning; a successful search/read does not.
- Cancel no longer increments the sidebar locally. After the cancel request
  succeeds the client refreshes the authoritative session list; the cancelled
  turn is stored as `（已停止）`, `pending_ask` is cleared on both server and
  client, and a cancelled-only session stays hidden until a successful turn.
- Empty book fingerprints no longer filter all history: `_is_current_turn` and
  `SessionStore.messages` treat an empty current fingerprint as “unknown/no
  filter”, matching `_turn_is_stale`; a non-empty current fingerprint still
  filters missing/different turn fingerprints.
- `SessionMeta.answered_count` (with a legacy fallback to `message_count`)
  distinguishes cancelled-only sessions from answered ones; reader hides the
  former, lab keeps all.
- Session deletion now acquires the same per-session work lock as chat/compact,
  closing the delete-vs-send TOCTOU where a late worker could recreate files.

Browser evidence:

- New no-tool answer: “你觉得黄药师这个人怎么样？一句话，别用工具。” ->
  2.9s, `observed_spans=0`, `本轮未查原文` shown.
- New tool answer: “郭靖第一次到张家口遇到谁？…” -> 4.1s,
  `observed_spans=8`, `本轮未引用原句` shown, no `本轮未查原文`.
- Cancel-only session: 36 rows before and after; successful follow-up in the
  same session makes it appear with `1 轮`.

## Independent subagent review #4

The fourth reviewer found no immediate data-loss P0, but flagged:

- Mixed answers can contain `recalled` quotes (real in the full book, not read
  this turn); a global “按记忆保留” note and a suppressed “未引用原句” warning
  can make them look verified.
- Cancel always returned `cancelled: true` even when no turn was active; the
  client could show `（已停止）` while the server had already saved a complete
  answer.
- Old sessions with missing fingerprints can show history in the UI while the
  model context filters it out, so a follow-up can appear to contradict history.

### Judgment

Accepted and fixed:

- The reader now shows both `本轮未引用原句` and `本轮有引文未回读原文` when
  applicable; the recalled warning is no longer suppressed.
- `cancelSession` now waits for the worker’s completion event (up to 8s) and
  returns `{cancelled, settled}`. When `settled`, the client reloads the session
  from the server; a completed answer replaces the local `（已停止）` instead of
  diverging.
- The reader shows a session-level banner when any turn is stale: “这个会话含
  旧正文历史，新提问不会带入旧轮次。建议新建对话。”
- Cancel-only sessions remain hidden via `answered_count`; a successful
  follow-up makes the session visible.

Deferred:

- Per-quote `verified/recalled/unverified` status and exact quote hashes. The
  reader currently uses a global recalled note plus observed-span/quoted-citation
  signals; a full evidence envelope is still the right structural fix.
- Forcing a read/search for factual no-tool answers. They are labeled
  `本轮未查原文` but not blocked.

Browser evidence:

- Cancel test: 39 rows, cancelled conversation shows `（已停止）`, first sidebar
  row remains a previous successful session, no console errors.
- Cancel API waits and returns settled; canonical reload replaces the local
  placeholder when the worker has already finished.

## Independent subagent review #5

The fifth reviewer focused on reader trust and found:

- A stale/old turn with stored quotes could show `引用 1 处` and
  `本轮未查原文` at the same time because missing `observed_spans` was
  defaulted to 0.
- An old cancelled-only session still displayed its planning preamble as an
  answer under `旧对话 · 1 轮`.
- The citation drawer opened a 21-line window and did not visually separate the
  exact quoted sentence.

### Judgment

Accepted and fixed:

- `get_session` now returns `observed_spans: null` when the field is absent;
  the reader maps it to `undefined` and does not show `本轮未查原文` for legacy
  turns. New turns still return 0 when no original span was observed.
- Loading a cancelled turn always renders `（已停止）`, regardless of any old
  preamble stored in the answer, and shows “这次已停止，可以重试。”
- The citation drawer now uses a ±3/2-line context window and renders the exact
  stored citation text in a highlighted `drawer-quote` block above the context.
- The stale-history banner remains visible for sessions with old-corpus turns.

Browser evidence:

- Stale simulation on `87be2a15cf8e`: banner
  “这个会话含旧正文历史，新提问不会带入旧轮次。” + per-answer stale note;
  no false `本轮未查原文` after the null/undefined fix.
- Citation drawer for the Yang Kang quote: exact quote block plus 78–84 context
  (7 lines), instead of the old 21-line window.
- Old cancelled transcript is normalized to `（已停止）` on load and at the
  `get_session` API boundary; the stored preamble no longer reaches any client.
  Browser check on an old `旧对话` session showed only `（已停止）` and
  “这次已停止，可以重试。” — no “我先用 Wiki…” planning text.
- API check on `125a75f71502`: `status=cancelled`, `answer="（已停止）"`,
  `observed_spans=null`, `stale_corpus=true`.

Deferred: per-quote evidence envelope, forcing tools for factual answers,
lab bundle separation, and `FinalAnswerPolicy`.

## Independent reviews #6/#7 — live reader journey bugs

Two live-journey reviewers found overlapping issues:

- Initial session selection used `message_count` while the sidebar used
  `answered_count`; a cancelled-only session could be opened but invisible.
- A successful retry did not update `answered_count`, so the session stayed
  hidden until refresh.
- A reloaded cancelled turn offered “可以重试” but had no retry button.
- Stop could be followed immediately by Continue; the async cancel callback
  could reload and replace the new turn.
- Retrying the same question after cancel produced two user bubbles on refresh.
- `stoppedText` leaked into another session, so “继续” could send the old
  question into the new session.
- Chinese IME Enter could submit a half-composed message.
- Stopping discarded already streamed substantive text.

### Judgment

Accepted and fixed:

- Initial selection and sidebar both use `(answered_count ?? message_count) > 0`.
- `done` increments `answered_count` for successful turns; cancelled-only
  sessions stay hidden.
- Loading a cancelled tail restores the “继续” banner with its question.
- A `cancelling` state disables composer/retry while the cancel settles.
- `loadSession`/`startNewSession` clear `stoppedText`/`retryText`.
- `loadSession` hides a cancelled/error turn when the next turn has the same
  question, so a successful retry leaves one user bubble after refresh.
- IME composition is ignored on Enter (`nativeEvent.isComposing`).
- Stop preserves a substantive partial answer with “（已停止，未完成）”, but
  discards planning preambles (“我先…/让我先…/先定位…”). The server applies the
  same heuristic before persisting and before `get_session` returns a
  cancelled turn.

Browser evidence:

- Cancel + continue + refresh: one user bubble, one answer; no duplicate
  question, no stray `（已停止）`.
- Reloaded cancelled tail: “继续” banner present.
- Stop then switch session: no “继续” residue.
- Normal turn and citation drawer still work; no console errors.
- Final smoke: reader header shows only `射雕英雄传 / 金庸 · 41 节`;
  41 session rows, 0 `0 轮` rows, no console errors.

This closes the reader-journey defects.

Follow-up from the final regression scan:

- Stopped partial answers keep their observed citations when the text is
  substantive; only preamble/placeholder answers clear citations.
- The sidebar “N 轮” now uses `answered_count`, matching the turns actually
  rendered after cancelled/error retries are folded.
- The composer stays editable while a cancel request settles; only send/retry
  are disabled, and the stopped banner remains visible with a disabled
  “继续” button.
- The lab panel is now lazy-loaded (`KnowledgePanel-*.js`, ~9 KB); reader bundle
  dropped from ~268 KB to ~261 KB.

## Reviews #9/#10 — final backend/frontend scans

Backend scan found:

- A model failure before any process/reasoning event did not persist the turn,
  so refresh lost the question and error.
- `get_session` did not expose the stored `error` detail.
- Cancelled turns cleared `result.citations`, but `_append_journal` rebuilt
  citations from `tool_trace`, leaving journal citations on “已停止” turns.
- A cancelled partial answer kept its citations while the reader showed the
  partial text.

Fixes:

- `send_message` always persists an error turn (with title/message_count/
  answered_count) even when no process events exist.
- `get_session` returns `error`; the reader shows a truncated failure note.
- Journal citations are forced empty for cancelled/error turns.
- Cancelled partial answers keep their observed citations; preamble-only stops
  still clear them.

Frontend scan found:

- `unansweredUserRef` was not cleared on failure/abort, so a later question
  filtered out the old failed question bubble.
- A stopped partial answer could still be misclassified as planning and lost.
- The composer lost focus after every turn because it is disabled while
  streaming.

Fixes:

- `runTurn` clears `unansweredUserRef` in its `finally`.
- Planning detection only applies to short text (≤120 chars) with explicit
  planning verbs; longer substantive partials are preserved.
- The composer is refocused after every completed/stopped turn.

Browser evidence:

- Successful turn ends with the textarea focused
  (`TEXTAREA:问一个人、一段情节，或者一个你拿不准的地方…`).
- Cancel + retry + refresh still yields one user bubble.
- No console errors.

## Review coverage

Eleven independent subagent review passes returned feedback over the reader
work: general full-review passes, focused reader-journey/trust passes, an
explore regression scan, and final backend/frontend targeted scans. No reviewer
found an unrecoverable data-loss P0 after the transaction and lock fixes. The
latest concrete defects were fixed; remaining suggestions are structural or
deliberate deferrals:

- a full evidence envelope with per-quote `verified/recalled/unverified` state;
- forcing a source check for factual no-tool answers;
- build-time lab separation/code splitting (the lazy chunk is done);
- `FinalAnswerPolicy` unification and remaining module splits.

## Round 2 — quote fast path

The remaining performance pain was explicit quote requests: 43–86s, 6–10 LLM
calls, 5–8 tools for one sentence. Added a `quote_mode`:

- `_wants_quote(question)` now switches a `tool_mode=all` turn to a
  locate-and-read tool set: `list_chapters`, `search_text`, `read_chapter`.
- The system prompt gets a turn-level note: locate once, read around the hit,
  answer when a quote is available; don't keep changing keywords.
- `question_start` records `quote_mode` for evidence.

Browser result:

- “引用一句原文说明杨康是怎么死的，100字内，可以剧透。”
  -> **14.4s**, 4 LLM calls, 4 tools, 106 chars, 2 quoted citations.
  Top cited lines are 103 and 81 of `第36章 大军西征`; the answer quotes
  “过了一会，杨康全身一阵扭曲，就此不动。” and the “第三条鲨鱼” exchange.
- Previous runs: 42.9s / 86.3s, 6–10 LLM calls, 5–8 tools.
- The answer is 6 chars over the 100-char request (within the 1.2x tolerance)
  and keeps both cited lines.

Non-quote value/simple questions are unchanged; the fast path only applies when
the user explicitly asks for original text/quote.

### Quote-mode follow-up

Search hits now carry `read_hint` (chapter/start/end), and quote-mode
`read_chapter` calls that start far from the hit are automatically redirected to
the hit window (`read_hint_override`). This prevents the common failure where
the model reads a chapter from line 1 and misses the hit at line 89/387.

Measurements for the same 黄蓉 question varied:

- 13.5s / 25.6s / 20.3s in earlier runs, 83.7s and 87.4s in later runs.
- The 87.4s run used 6 LLM / 6 tools and 2 `read_hint_override` events; it
  quoted a real line 387 of `第07章 比武招亲` (“一个满脸煤黑……”), but that is
  a later scene, not the first restaurant appearance. The answer is grounded
  but still misreads “第一次出场”.
- The book map’s chapter 7/8 summaries do not mention 黄蓉, so `book_memory`
  cannot correct this; map navigation quality is the limiting factor for this
  ambiguous question.

This is now a content/map-quality issue, not a citation-provenance issue.

Additional guards:

- `read_hint_override` rewrites a quote-mode `read_chapter(chapter, start=1)` to
  the nearest search-hit window when it is far from the hit. The 87.4s run used
  two overrides (chapter 8, lines 375–435) and produced a verified quoted
  citation.
- Tool traces now record `args_for_exec`, not the model’s original args, so
  citation provenance matches the actual read range.
- The chapter-summary prompt now requires naming a main character on first
  appearance / identity reveal. Existing map rows are not backfilled; the
  current `射雕` map summaries for chapters 7/8 still omit 黄蓉, which is why
  `book_memory` cannot resolve “第一次出场” reliably.

### Round 2 review 1

The first Round 2 reviewer found three quote-mode risks:

- `_short_quote_answer` trusted quotes that were not in `misses`, which did not
  prove they were observed this turn; recalled/memory quotes could be
  “deterministically” promoted to the final answer.
- `quote_mode` dropped `stats` and relied on top-24 relevance hits, making
  “first/earliest” questions choose later scenes.
- `read_hint_override` used the whole 61-line window as zero distance, kept
  hints across old searches, and logged only the override.

Fixes:

- `_short_quote_answer` now requires each quote part to be present in this
  turn’s observed read spans (`_quote_is_observed`); full-corpus-only quotes
  cannot become the deterministic answer.
- `stats` is back in quote-mode tools; `read_hint` carries the exact hit line;
  hints carry a search sequence and only the latest search’s hints are used.
- Override distance uses the hit line, not the window edge; the log records
  `hit_line` and `search_seq`.
- Non-quote search observations drop `read_hint` before entering context.

Remaining from this review: “first appearance” still depends on map/search
coverage; the current 射雕 map summaries omit 黄蓉, so the fast path can still
pick a later scene even when the quote is correctly verified.

### Round 2 quote measurements after hardening

- Yang Kang quote request: 14.4s with 4 LLM / 4 tools in the clean run;
  after stricter verification/override gating, another run took 23.5s and
  returned a verified quote from `第40章 华山论剑`
  (“他难道不是中了老毒物的蛇毒而死吗”). It is evidence for the death, though
  not the death-scene sentence.
- Another Yang Kang run regressed to 104s / 10 LLM / 9 tools and ended with an
  honest “没读到原句” because broad search hits pointed at chapters 26/35/39.
  `read_hint_override` was tightened to chapter-start reads only and latest
  search hints only to prevent old/irrelevant hits dragging it away.
- 黄蓉 first-appearance request varied 13.5s–87.4s; the fast path found real
  quotes but sometimes a later scene, and the current map cannot disambiguate.
- Conclusion: quote mode is a clear latency win on well-scoped questions, but
  ambiguous “first appearance”/distributed-event questions still depend on map
  and search quality. Do not claim universal latency improvement.
- Added `BOOKFRIEND_QUOTE_TIME_BUDGET_S` (default 90s): a quote-mode turn that
  exceeds it forces the final answer instead of running to the 180s global
  budget. The log records `quote_budget`; the cap is configurable and does not
  truncate an already streaming answer.

### Round 2 review 2

The second reviewer repeated the three quote-mode concerns: over/under-triggered
quote intent, read-hint override replacing explicit ranges, and deterministic
short extraction dropping explanations. The current tree already contains the
fixes from review 1; we added the missing “原文里/中怎么说” phrasing and
confirmed:

- `原文说杨康为什么…` -> not quote mode;
- `原文里怎么说` / `贴一下那段原文` / `给我原文` -> quote mode;
- `引用一句原文，100字内解释为什么` -> quote mode but **not** short-quote
  extraction (explicit analysis is preserved);
- read-hint override only applies to chapter-start reads (`start <= 5`,
  `end <= 100`) and only the latest search’s hints.

### Round 2 reviews #3/#5 — backend and quote edge cases

Review 3 found:

- Cancel events were keyed only by session; an old worker’s `finally` could pop
  a new turn’s done event, making Stop ineffective or cancelling the new turn.
- After corpus replacement, Journal entries/digest still exposed old citations
  even though the chat hid them.
- Invalid UTF-8 in session/Journal files could 500 the whole page.

Fixes:

- `_cancel_events`/`_turn_done_events` now store `(turn_token, event)`; worker
  finalization only removes its own token, and cancel only signals the matching
  current turn.
- `/journal` entries and `JournalStore.digest` filter by corpus fingerprint
  (with session-meta fallback), matching the chat path.
- Session and Journal readers decode with `errors="replace"` and tolerate
  OSError; a corrupt byte no longer 500s the page.

Review 5 found:

- Stale search hints could still redirect later chapter-start reads.
- The 90s quote budget only checks at step boundaries and forced quality retry
  could still make another unbounded call.
- Short-quote extraction picked the shortest quote and could exceed the limit.

Fixes:

- `search_hints.clear()` on every quote-mode search, so only the latest query’s
  windows are used.
- `enforce_answer_quality` returns without another LLM call once the quote
  budget is exhausted; the step-boundary cap remains configurable.
- Short-quote extraction picks the longest verified quote that fits the limit,
  drops the chapter title if that would exceed the limit, and falls back to the
  shortest verified quote only when none fit.

Standalone checks:

- Session/Journal readers returned the valid lines and skipped invalid bytes
  (`session_records` / `journal_entries` scripts).
- `JournalStore.digest(corpus_fingerprint="new")` returned only the new entry.
- `_wants_quote` cases: analysis “原文说…” false; “原文里怎么说/贴一下那段原文”
  true; “引用+解释” not treated as quote-only.

### Round 2 review 7 — navigation and event races

Fixes:

- Turn cancel/done events are now installed under `_turn_state_lock`, and the
  worker only removes its own token; the two-event installation window is
  closed.
- Journal backfill now applies the same cancelled/error rules as live append:
  no citations, `（已停止）` for cancelled, empty excerpt for error.
- `BookMap` query matches a character/scene name embedded in a natural-language
  query (`instr(query, name) > 0`), not only `name LIKE %query%`.
- Character ordering puts unknown `first_chapter=0` after known chapters;
  scene chapter lists are sorted and scenes are ordered by earliest chapter.
- Quote-mode hint warns that `first_chapter=0/空` is not authoritative.

Remaining map risk: the current 射雕 map still has no `郭靖`/`黄蓉` entity and
its chapter 7/8 summaries omit 黄蓉, so “first appearance” questions can remain
slow or pick a later scene even with correct citations. This is data coverage,
not a citation bug.

### Round 2 reviews #8–#10 — final edge cases

Review 8:

- The quote-budget early return skipped local quote/length checks.
- 8–11 character quotes were ignored by the main `min_len=12` checks and could
  trigger a false “no quote” retry.
- `read_hint_override` could rewrite an explicit “chapter opening” read.

Fixes:

- Budget exhaustion now still marks unverified quotes, appends the honest
  “no original sentence” note, and adds an overage note; it only skips the extra
  LLM retry.
- Main final-answer quote detection uses `min_len=8`; `_unverified_quotes` now
  checks short quotes with a citation cue.
- `read_hint_override` skips questions asking for 开头/章首/第一段/开篇.

Review 9:

- The active reader session could disappear from the sidebar when
  `answered_count=0`.
- Reloaded `error` turns were not recognized as failed and had no retry entry.
- The focus restore could steal focus from an open citation drawer.

Fixes:

- The active session is always included in the reader sidebar.
- `loadSession` includes `error` status in failure styling and restores an
  error banner/retry action for a trailing error turn.
- Focus restore is skipped while `.drawer-layer` exists.

Review 10 (docs):

- README described verifier and two-kind citations as current, but the Web path
  does not wire verifier/claim check and reader shows only quoted citations.
- Reader plan status contradicted its own checked browser-acceptance item.

Fixes:

- README now labels verifier/claim check as experimental/not wired, and
  describes reader-quoted vs lab-audit citations.
- Reader plan status now states exactly what passed and what remains (real
  replacement, map coverage).

Final browser checks:

- Session switch: active row changes, composer re-enabled, no console errors.
- Normal turn: answer `黄蓉`, textarea refocused, no console errors.
- Cancel: `（已停止）` + continue entry, no console errors.
- Lab lazy chunk still loads on demand; reader bundle ~261KB, lab chunk ~9KB.

At this point all 10 Round 2 review passes have returned and their actionable
findings have been addressed or explicitly deferred.

Final quote smoke after all fixes:

- “引用一句原文说明杨康是怎么死的，100字内，可以剧透。”
  -> **16.8s**, quote “过了一会，杨康全身一阵扭曲，就此不动。”,
  `第36章 大军西征`, 1 quoted citation, no console errors.
- This is the target shape: one verified original sentence, correct chapter,
  one reader citation, conversational latency. Remaining reviewer suggestions are
structural (evidence envelope, forced factual tools, lab bundle, policy
unification) rather than today-visible reader bugs.

## Round 2 — canonical reader question

Following the user's feedback, artificial 50/100-character and spoiler tests
were replaced by one natural question: “你觉得对郭靖影响最大的是谁”.
The full test definition and run table are in
`docs/CANONICAL_READER_TEST.md`.

Baseline problems:

- 82.2s; the 45s step timeout cut a final answer after content had started.
  The stream opened with 黄蓉 and the final answer with 洪七公+黄蓉, a silent
  stance flip.
- The retry prompt could change the judgment (one run switched to 江南七怪),
  and a retry could introduce a second unverified quote.
- Unverified quotes received a trailing system-style note that repeated the
  quote fragments.

Fixes:

- The 45s step budget is now per step and only fires before that step's first
  content delta; once an answer is visible, it is not cut off.
- A forced rewrite emits a visible `重新整理回答` status and resets the partial
  draft, so the reader does not see a silent stance flip.
- The retry prompt preserves the original judgment and paragraph structure,
  and forbids introducing new quoted text that is not in this turn's tool
  results.
- Famous lines not found in tool output are not quoted as original text.
- Unverified quotes are de-quoted and get a local
  `（这句我没在原文里核到）` caveat instead of a trailing fragment list.
- Comparison questions must pick one first-place person, not an “A+B” combo.
- The 90s quote budget still skips only the extra rewrite, not local quote
  validation.

Browser results after fixes:

- 35.9s / 4 LLM / 4 tools / 592 chars / 4 quoted — 李萍.
- 25.2s / 3 LLM / 3 tools / 630 chars / 3 quoted — 李萍.
- 55.7s / 5 LLM / 5 tools / 837 chars / 1 quoted — one quote retry, inline
  caveat path.
- 30.6s / 3 LLM / 3 tools / 590 chars / 5 quoted — no retry, no caveat note,
  no console errors.
- 35.3s / 3 LLM / 3 tools / 683 chars / 2 quoted — final smoke after the
  per-step timeout polish; no retry, no caveat note, no console errors.
- The last five runs all chose 李萍; no stream/final stance flip; status stayed
  `在翻书` -> `接着看`.

Remaining:

- A provider call has no hard deadline after the first content delta.
- One run still spent 20–25s on a quote retry; the rewrite prompt now bans new
  quoted text, but this needs more samples.
- Cross-run stance can still vary if the search path differs; the current
  sample is stable.

## Round 2 — interleaved narration

The reader asked why the agent no longer says something, calls a tool, says
more, and keeps going.  The old server cleared streamed prose as soon as a tool
committed, and the prompt forbade reader-facing text before tools.

Fixes:

- Prompt now allows one short natural sentence before a tool call
  (“我先翻一下第38章”) and forbids internal planning/drafts.
- Server emits `narration_commit` when a tool-call response carried streamed
  prose; the frontend moves it to a muted live narration block instead of
  deleting it.
- A retry `delta_reset` clears only the current answer draft, not narration.
- The agent accumulates narration and prepends it to the final answer, so the
  words survive completion and refresh.
- A planning-only guard retries once when the final content is only
  “再读/确认一下”; a repeat becomes a failed turn instead of a fake answer.
- Removed `_looks_like_planning` / `isPlanningPreamble` filtering so narration
  is persisted and shown after cancel/refresh.

Evidence:

- Browser run G: 48.7s, 4 LLM, 4 tools, 667 chars, 3 quoted, 1 narration.
  Live log: “我先翻翻郭靖母亲李萍…” first appeared as a draft, then moved to
  the muted narration block, then the final answer streamed below it.  Final
  message kept both; no console errors.
- SSE run H with a quote retry: 67.1s, 4 LLM, 3 tools, 965 chars, 1 narration,
  1 quoted.  Narration stayed through the retry; final answer complete.
- A run that ended with “再读这章末尾，确认李萍最后的选择。” exposed the
  planning-only failure; the guard now retries that shape.

Remaining:

- Narration adds 10–20s and can repeat obvious steps.
- Explicit word limits include narration; decide whether to exempt it.
- A cancel before the first narration still shows only “（已停止）”.
