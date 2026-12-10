# Frontend Rewrite Brief

Status: first pass implemented in `web-next/`; served at `/`, legacy lab at
`/legacy/`  
Created: 2026-12-10  
Related: `docs/ENGINEERING_ROADMAP.md`

## 一句话方向

把“书房”重写成 **一间安静、精致、可长期使用的阅读室**：保留纸墨书卷气，
借 DeepSeek 官方页面的克制、留白、层级和单一主操作，但不套它的蓝色 AI
皮肤，也不套通用 SaaS 模板。

## 参考与反参考

### 借 DeepSeek 的部分

- 一个屏幕只有一个明确主操作。
- 大留白 + 居中/偏心的清晰构图，不靠堆卡片制造丰富。
- 低对比表面、柔和层次、少量阴影；不用重边框划分区域。
- 字号/字重/间距有明确层级；标题有分量，正文不抢。
- 动效少而准：一个协调的入场/状态变化，不是每个元素都 fade-in。
- 输入区是“邀请”，不是一张表单；主按钮明确、圆润但不过度。

### 不借的部分（否则会变成另一种 AI 味）

- 蓝紫渐变 hero、光晕 blob、玻璃拟态。
- 大圆角药丸按钮铺满页面。
- 三列 feature card、假 dashboard、装饰性网格。
- Inter/Roboto 作为唯一字体；中文回退到 SimSun 不做处理。
- 每个 section 都 fade-in、都用同一个 easing。
- emoji 当图标；无意义的“AI 助手”头像/光球。
- 空洞的“智能/未来/探索”文案。

## 视觉身份

### 保留

- 暖纸底：不是纯白，是有温度的纸。
- 墨色正文：高对比但不死黑。
- 朱砂只做强调：链接、引用、当前状态、少量标记。
- serif 阅读：正文是书，不是聊天记录。
- 文案语气：像一个读书人，不像客服/研究员。

### 调整

- 阅读列从“全宽”收到 680–760px；正文 17–18px，行高 1.8–1.9，
  每行 35–45 汉字。
- UI 字体与阅读字体分开：UI 用干净的中文 sans，正文用 serif；
  明确测试 Windows / macOS 的实际回退。
- 边框变轻：composer 不再用最强对比；用表面色差 + 一条细线 + focus ring。
- 头像/标记从“小方框里一个书字”改成更克制的 bookish monogram 或纯文字标记。
- 空态/加载/错误有专门的构图，不是把文字丢进空白。

## 页面与状态

### 书架（Library）

- 有书时：书架优先，上传是次级 CTA（顶部/侧边/拖拽覆盖层），不能把书架
  推到首屏以下。
- 无书时：上传是主操作，但 dropzone 不要像通用组件；用“把一本书放进来”
  的编辑式构图。
- 书卡：书名、作者、章数/字数、最近阅读、继续读；hover/focus 有明确反馈。
- 状态：上传中、解析中、失败、可聊、旧语料。

### 会话侧栏（Sessions）

- 按时间分组：今天/昨天/更早。
- 每行：标题（首问截断）+ 时间 + 轮数 + 一句最后回答摘要。
- 当前会话明确高亮；hover 出现重命名/删除；支持搜索/过滤。
- 空态：不要显示“新对话 0 轮”的幽灵行。
- 移动端：抽屉，打开时焦点陷阱，Esc 关闭。

### 聊天（Chat）

- 阅读列居中，消息不以“左右气泡”为主；用户消息右对齐、轻表面，
  助手正文是页面主角。
- 助手消息结构：narration（浅色、左侧细线）→ 工具状态（紧凑、可折叠）→
  正文 → 引用入口。
- 引用入口：`引用 3 处` 是低调链接，不是按钮墙；抽屉里显示原文、章节、
  行号、上下文，支持键盘关闭和复制引文。
- composer：底部 dock，最大宽度与阅读列一致；多行自适应；发送是明确的
  主按钮/图标；停止是清晰但克制的次要动作。
- 状态：在翻书 / 在第 X 章 / 重新整理 / 正在重连 / 已停止 / 失败，
  每种都有不同文案和动作，不重复三遍。
- 长回答：段落间距、引用块、strong、列表都要有阅读节奏；不要全宽墙。

### 关键状态清单

- 首次进入、无书、有书、上传中、解析失败、可聊。
- 空会话、首问、流式首 token 前、narration、工具中、重试、完成。
- 停止、失败、断线、重连、恢复、旧语料、引用为空。
- 超长标题、超长回答、超长引用、移动端键盘、reduced motion。

## Design tokens（初稿）

```css
--paper: #f4efe6;
--surface: #fbf8f1;
--surface-raised: #fffdf8;
--ink: #1f1b16;
--ink-soft: #4b4338;
--muted: #6b6155;
--faint: #8d8172;
--line: #ddd2c0;
--line-strong: #c9bca8;
--accent: #9b3f2c;
--accent-soft: #f0ddd4;

--font-reading: "Source Han Serif SC", "Noto Serif CJK SC", "Songti SC",
  "STSong", serif;
--font-ui: "Source Han Sans SC", "Noto Sans CJK SC", "PingFang SC",
  "Microsoft YaHei", sans-serif;

--space-1: 4px;
--space-2: 8px;
--space-3: 12px;
--space-4: 16px;
--space-5: 24px;
--space-6: 32px;
--space-7: 48px;
--space-8: 64px;

--radius-sm: 2px;
--radius-md: 4px;
--radius-lg: 8px;
--shadow-soft: 0 1px 2px rgb(31 27 22 / 6%), 0 8px 24px rgb(31 27 22 / 4%);
--motion-fast: 120ms;
--motion-base: 180ms;
--motion-slow: 240ms;
```

原则：一个 accent；圆角克制；阴影只给浮层；间距只用 token；字号/行高
成对定义；不要临时 px。

## 组件清单

- `ui/`: Button, IconButton, Link, Input, Textarea, Dialog, Drawer, Tooltip,
  Menu, Toast, Skeleton, Spinner, ProgressDots, VisuallyHidden.
- `library/`: BookCard, BookShelf, UploadDropzone, UploadProgress, EmptyLibrary.
- `sessions/`: SessionList, SessionGroup, SessionRow, SessionSearch, RenameDialog.
- `chat/`: ChatLayout, MessageList, UserMessage, AssistantMessage, Narration,
  ToolTrail, Composer, SendButton, StopButton, ErrorBanner, RetryBar.
- `citations/`: CitationLink, CitationDrawer, QuoteBlock, SourceContext.
- `status/`: StatusLine, ReconnectBanner, StaleCorpusBanner, OfflineBanner.

每个组件至少四个状态：default / hover / focus-visible / disabled；复杂组件
再加 loading / error / empty / long content。

## 工程栈与结构

```text
web/src/
  app/            router, providers, error boundary
  features/
    library/
    sessions/
    chat/
    citations/
  ui/             primitives
  lib/            api client, query keys, stream parser, format
  styles/         tokens.css, base.css, utilities.css
  routes/         library, book, session
```

- React 19 + Vite + TypeScript strict.
- React Router：`/books/:bookId`, `/books/:bookId/sessions/:sessionId`,
  citation 用 query/state；刷新和前进后退可用。
- TanStack Query：books/sessions/session detail/context；mutation 统一处理
  loading/error/invalidate。
- `useTurnStream`：SSE 解析、narration/answer 分段、重连、取消、retry，
  以 reducer 管理，不塞进页面组件。
- Radix UI primitives：Dialog/Drawer/Menu/Tooltip；焦点陷阱和键盘行为不自己写。
- CSS Modules + tokens；不用默认 Tailwind/shadcn 主题。
- Vitest + RTL；Playwright E2E + 视觉快照；axe + Lighthouse CI；
  ESLint + Prettier + Stylelint。

## 质量门槛

- 360 / 768 / 1440 三档截图通过；无横向溢出；移动键盘不遮 composer。
- 键盘全流程：打开书 → 发问 → 停止 → 重试 → 引用抽屉 → 关闭。
- 屏幕阅读器：状态变化用 aria-live，但不要每个 token 都播报。
- 对比度 WCAG AA；focus-visible 不被移除；reduced motion 生效。
- Lighthouse accessibility >= 95（当前 100，保持）。
- 首屏 JS 预算：reader 路由 <= 120KB gzip（当前单 chunk 82KB，重写后按路由拆）。
- 长会话列表 100+ 行不卡；流式 delta 不触发整页重渲染。
- 无 console error；错误上报带 `request_id` / `turn_id`。
- 视觉回归：关键页面/状态快照 diff 必须人工确认。

## 当前截图审计（具体问题）

1. 正文全宽约 60+ 汉字，长段落阅读疲劳；需要 680–760px 阅读列。
2. composer 边框是页面最强线条，像表单；发送按钮是独立描边方块，主操作弱。
3. 停止状态重复三遍；需要一个统一、克制的“已停止 + 继续”收尾。
4. 会话侧栏 40+ 条同名记录，只有“0 轮/1 轮”；需要时间、摘要、分组、搜索。
5. 书架页已有书时，上传 dropzone 仍占首屏，书架在下方；主次倒置。
6. 助手“书”字小方框像占位符；需要更精致的身份标记。
7. 字体栈依赖 Inter/Segoe UI/SimSun 回退；Windows 阅读质感不稳定。
8. 空态/等待态大面积留白；需要 skeleton、进度叙事、时间感。
9. 长回答没有目录/进度/回到顶部；阅读长文时缺少位置感。
10. 引用抽屉是上下文窗口 + 精确引文块，但缺少行高亮/定位/复制反馈。

## 重写顺序

1. 写 tokens + primitives + 状态页；先不碰业务页面。
2. 搭 Router + Query + `useTurnStream`，用旧 UI 行为做 Playwright smoke。
3. 重写书架 + 会话侧栏；先解决回访用户找书/找会话。
4. 重写聊天阅读列 + composer + narration/tool 状态；解决阅读和等待感。
5. 重写引用抽屉 + 空/错/断线/移动端。
6. 截图自评 3 轮：每轮记录“哪里不舒服”，修完再进下一轮。

## 开放问题

1. 视觉方向选 A（纸墨 editorial + DeepSeek 克制，推荐）还是 B（更接近
   DeepSeek 冷色极简）？
2. 书架和会话侧栏：桌面是否保留常驻左栏，还是默认抽屉、只留阅读？
3. 引用抽屉：右侧抽屉 vs 底部 sheet（移动端）？
4. 是否需要“阅读进度/目录”作为首版范围，还是放到后续？

## First pass implemented (2026-12-10)

The rewrite lives in `web-next/`; the backend serves it at `/`. The old app is
preserved at `/legacy/` for lab/debug (`/legacy/?lab=1`).

Direction chosen: A. paper/ink editorial + DeepSeek restraint. No blue AI-SaaS
skin, no generic card grid, no gradient hero.

Implemented:

- Route structure: `/`, `/books/:bookId`, `/books/:bookId/sessions/:sessionId`.
- Library: shelf-first when books exist; compact secondary upload; editorial
  empty state with a large dropzone; upload metadata dialog.
- Sessions: grouped by today/yesterday/last seven days; search; time + turns;
  active state; mobile drawer via Radix Dialog.
- Chat: 720px reading measure, serif body, quiet user bubble, assistant mark,
  narration block, compact status line, source link, ask card, stopped/error
  banners.
- Sidebar setting “边查边说（旁白）”: on by default, persisted in
  `localStorage`; off discards tool-call prose, adds a no-preamble system
  instruction, and still keeps the tool/status line.
- Composer: single soft surface, inline send/stop, auto-resize, desktop/mobile
  hints.
- Citations: Radix Dialog; quote block + context with line numbers; warning
  plus context on mismatch; mobile bottom sheet.
- Streaming: `useTurnStream` reducer, turn id, SSE ids, automatic resume,
  narration commit, stop/continue, error taxonomy copy.
- Engineering: React 19 + Vite + TypeScript strict, React Router, TanStack
  Query, Radix Dialog, design tokens, route-level code splitting, ESLint,
  Prettier, Vitest, `tsc --noEmit`.

Visual audit fixes from the first screenshot pass:

- Reading column no longer full width; 720px max.
- Composer no longer the strongest border; one quiet surface.
- “已停止” no longer repeats three times; one stopped message + one continue
  action.
- Session list has grouping/search/time; no more bare “0 轮/1 轮” wall.
- Library shelf is above the fold when a book exists; upload is secondary.
- Assistant mark is a vertical seal, aligned top; mobile shows a small seal
  above the answer.
- Font stack no longer starts with Inter; UI and reading fonts are separated.
- Mobile harness (390/768) used to catch: hidden assistant mark, desktop
  keyboard hint on mobile, cramped drawer.

Evidence:

- Library page Lighthouse: **100 accessibility / 100 best practices / 100 SEO**.
- Chat page Lighthouse: **100 accessibility / 100 best practices** (SEO dev
  report only).
- Reader initial JS: ~93.9KB gzip main + 7.5KB chat chunk + 20.4KB shared
  primitives; library chunk 2.5KB. No console errors.
- Browser tests: new session, send, stream, stop, continue, session switching,
  back/forward, citation drawer, mobile drawer.
- Disconnect harness: first POST truncated after 8 SSE events; app issued
  `GET /turns/{id}/stream` with `Last-Event-ID`, resumed, and completed the
  answer with no duplicate bubble or console error.

Still open:

- Visual snapshot baselines are not committed; functional Playwright + manual
  screenshots are the current acceptance.
- Lab mode/context/knowledge panel remain only in the legacy app by decision:
  they are internal tools, not reader features. `/legacy/?lab=1` stays.
- 100+ session rendering performance is not measured; grouping/search is in
  place and the list is capped only by data.
- Long-running turns can still be 60–90s for comparison questions; quote turns
  dropped to ~27s after the read-hint change.
- Cross-turn stance is fixed for exact repeats and explicit follow-ups; very
  indirect topic shifts still rely on the model honoring the stance prompt.
- Refreshing during a turn now keeps the question and draft and reattaches
  (`docs/TURN_STATE_PERSISTENCE.md`); a server restart marks the turn
  interrupted and offers retry, it does not auto-continue.

## Reader E2E (2026-12-10)

- `npm run test:e2e` runs 18 Playwright tests against the real backend:
  - library → session, narration persistence, citation drawer focus trap,
    responsive 390/768/1440, long-answer scroll, reduced motion, upload dialog;
  - deterministic SSE states: ask card, cancelled/continue, error/retry,
    truncated stream resume with `Last-Event-ID`, active-turn snapshot reattach;
  - disposable session delete API and deleting the active session;
  - library visual baselines at 390/768/1440.
- Chrome channel is used instead of downloading a browser.
- All 18 pass; no console errors in the covered flows.
