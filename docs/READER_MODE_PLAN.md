# Reader Mode Development Plan

Branch: `feat/reader-mode` (pushed to origin).
Status: reader surface, compact process, quoted-only citations, session cleanup,
quote fast path and the canonical reader question are implemented. Browser
acceptance passed for open/ask/citation/refresh/cancel/retry/lab and for
“你觉得对郭靖影响最大的是谁”; real corpus replacement and map first-appearance
coverage remain pending.
Dependency: `docs/READER_MODE_RESET.md`.

Coding guardrails: `docs/CODING_PREFERENCES.md`.

## Goal

Restore the default product to the original shape: **open a novel, talk to a
book friend, see the original text when needed.** Keep the current evidence
engine, hide the lab.

## Progress

- [x] Reader/lab surface switch via `?lab=1`; default is reader.
- [x] Reader header hides knowledge, context chip, and mode label.
- [x] Compact process status instead of the full process panel.
- [x] Reader shows only verified quoted citations; observed citations without a quote show “本轮未引用原句”; no observed original spans show “本轮未查原文”.
- [x] Session list hides zero-message and cancelled-only entries; old real sessions show as “旧对话”; initial load prefers an answered conversation.
- [x] Setup banner copy no longer hardcodes `MIMO_API_KEY`.
- [x] Browser acceptance for open/ask/citation/refresh/cancel/retry/lab; a real
  corpus replacement followed by an old-session check is still pending.

## Round 2 additions

- [x] Quote requests use a locate-and-read tool set and a 90s configurable
  budget (`BOOKFRIEND_QUOTE_TIME_BUDGET_S`).
- [x] Search hits expose `read_hint`; chapter-start quote reads can be
  redirected to the latest hit window.
- [x] Short quote requests use a deterministic verified-quote fallback instead
  of truncating a long draft.
- [x] Cancel events are bound to a per-turn token; stale workers cannot cancel
  or settle a new turn.
- [x] Journal entries/digest are filtered by corpus fingerprint.
- [x] Session/Journal readers tolerate invalid UTF-8.
- [x] Canonical reader question “你觉得对郭靖影响最大的是谁” passes: final
  narration smoke 48.7s, 4 LLM calls, 4 tools, 3 quoted citations, no
  stream/final stance flip, no console errors. Full run table:
  `docs/CANONICAL_READER_TEST.md`.
- [x] Interleaved narration: a short natural sentence before tools stays visible
  in a muted live block, survives retries and completion, and is included in the
  final message; a planning-only ending is retried instead of accepted.
- [x] Tool-phase timeout only fires before a step's first content delta; forced
  rewrites show `重新整理回答`; retries preserve the judgment and cannot
  silently switch people.
- [x] Unverified quotes are de-quoted with an inline caveat instead of a
  trailing system note.
- [ ] Real corpus-replacement + old-session browser acceptance.
- [ ] Map first-appearance coverage for ambiguous character questions.

## Workstreams

### 1. Surface switch (reader / lab)

- Add one frontend mode source. Initial implementation: `?lab=1` enables lab
  mode; later replace with `VITE_BOOKFRIEND_LAB=1` for deployment.
- `App.tsx` passes `labMode` into `ChatView`.
- Reader mode hides: knowledge button, context chip/panel, header mode label,
  experimental panels, full process/reasoning.
- Lab mode preserves current behavior.
- Acceptance: default URL has no knowledge/context/mode UI; `?lab=1` restores
  the current lab surface.

### 2. Header and chat chrome

Files: `web/src/components/ChatView.tsx`, `web/src/components/LibraryView.tsx`,
`web/src/types.ts`, `web/src/api.ts`, `web/src/styles.css`.

- Remove the `通用阅读模式` / `阅读档案 X` label from the reader header.
- Remove `知识 库` and `上下文 1%` from the reader header.
- Keep title, author, chapter count, back, new conversation, stop.
- Make the setup banner use “模型 API key” instead of hardcoded `MIMO_API_KEY`.
- Acceptance: a reader sees only book identity and conversation controls.

### 3. Process panel

- Add a compact reader status instead of `ProcessPanel`:
  - running: one line from the latest process step, e.g. `正在查原文` /
    `正在读第 36 章`;
  - done: either hide it or leave a muted `已查原文`;
  - never show reasoning, tool lists, step counts or elapsed seconds.
- Keep the full `ProcessPanel` for lab mode.
- Acceptance: a simple tool-using turn shows at most one status line; no
  English inner reasoning is visible.

### 4. Citations

- Reader mode: keep only `quoted` citations, cap at 3; button `引用 3` or
  `查看原文`.
- Remove `查过 N` from the reader button. The drawer shows only the selected
  quotes.
- Keep all citation kinds and the “查过” expansion in lab mode.
- Acceptance: a one-word answer does not show 8–12 citation entries; every
  visible citation opens the correct chapter/line.

### 5. Session list

- Do not create a backend session on “新对话” until the first message is sent,
  or hide zero-message sessions from the reader list.
- Reader list shows non-empty sessions only, named by the first user question.
- Collapse older failed/cancelled turns; keep at most the latest retry
  affordance. Lab mode can show all turns.
- Acceptance: no `新对话 0 轮` noise; failed/cancelled turns do not accumulate
  in the reader sidebar.

### 6. Lab access

- Hide `KnowledgePanel`, `buildBookMap`, `consolidate`, `selectPrior`,
  `runEval` from reader mode; keep endpoints untouched.
- Lab entry: `?lab=1` (first step) and optionally a developer menu later.
- Do not delete the backend modules in this phase. After reader-mode validation,
  remove features that show no reader-quality benefit.

### 7. Local test data cleanup

- Local `data/library` contains test sessions (`新对话 0 轮`, cancelled turns).
- Do not add production code to delete user data.
- For our E2E book, clear only test sessions/metadata before final browser
  acceptance; keep the raw book.
- Acceptance: fresh reader journey starts with a clean sidebar.

## Test plan (browser, no pytest)

1. Open `/`; upload/open 《射雕英雄传》; confirm no knowledge/context/mode chips.
2. Ask five real questions: one simple fact, one character, one scene, one
   value judgment, one multi-hop. Record elapsed, visible status, citation count.
3. Click every visible citation; confirm chapter/line opens the quoted text.
4. Refresh; confirm sessions/history survive and no lab UI appears.
5. Start a question and click Stop; confirm one cancelled turn, retry works, and
   the sidebar does not accumulate duplicate failed turns.
6. Open `?lab=1`; confirm the knowledge/process/eval surface is still available.
7. Compare reader vs lab screenshots for accidental leftovers.

Quality targets:

- evidence: every factual answer that uses specifics has a working citation;
- UX: no internal reasoning, no step counts, no percentage chips;
- latency: simple <20s, medium <60s, complex <120s (best effort; model-dependent);
- cost: no increase in tool calls from the UI change.

## Out of scope

- Deleting the knowledge/eval backend now.
- Changing the agent loop, map builder, citations storage, replacement logic.
- Java control plane.
- New experimental features.

## Rollback

- Reader/lab is a frontend switch; flipping the flag restores the current lab
  surface.
- No data migration is involved.
- Branch `feat/reader-mode` can be discarded without touching `main`.

## Sequence

1. Add mode flag + hide header/lab UI.
2. Compact process status.
3. Citation reader cap.
4. Session cleanup.
5. Copy/setup banner.
6. Browser acceptance and screenshots.
7. Only then consider backend pruning of unused lab features.
