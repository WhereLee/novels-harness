# Engineering Roadmap

Status: draft for discussion; P0 reliability implemented  
Created: 2026-12-10  
Scope: AI-chain reliability, frontend engineering, evaluation, and the next
reader-quality loop.

Progress: turn idempotency, per-turn event log, SSE resume, total provider
deadline, fast cancel, and reader error copy are implemented. Evidence is in
`docs/AI_RELIABILITY_ITERATIONS.md`. Circuit breaker, second-provider fallback,
metrics dashboard, and fake-provider fault CI remain P1.

## 结论

Reader 的核心体验已经不再是最大瓶颈：主问题能给出有立场、有场景、有引用的
回答；断线、取消、重试、引用、旁白都有基本行为；reader 页面 Lighthouse
accessibility / best-practices / SEO 都是 100。

但它现在仍然是一个“跑得不错的原型”，不是“工程产品”。主要差在三层：

1. **AI 链路只在 happy path 上稳**：超时、重试、fallback 有一些，但没有
   turn 级幂等、断线续传、总 deadline、熔断、错误分类和可观测指标。
2. **前端是手写页面，不是前端工程**：`ChatView.tsx` 约 1620 行、
   `styles.css` 约 1866 行；没有 router、server-state 层、组件测试、
   E2E、视觉回归、设计 token 体系；视觉上也有明确的阅读体验问题。
3. **评测没有闭环**：目前靠主问题 + 手工浏览器验收；没有按问题类型组织的
   regression suite，没有故障注入，没有引用/立场/延迟的基线。

这三层不解决，继续加功能只会让“能用”与“精致”之间的差距变大。

## 现在不缺什么

- 回答有明确立场，能比较候选人，不是百科式罗列。
- 引用只展示能回到原文的 `quoted`；未核引文会去引号并就地标注。
- 工具调用前后的短旁白能保留，重试时不会被清掉。
- 取消、重试、刷新、引用抽屉、旧语料提示都有真实浏览器证据。
- 纸色/墨色/朱砂的视觉身份是差异点，不应该在重写中丢掉。
- reader 页面的可访问性基础很好，重写要保住，而不是重新学。

## AI 链路：缺的是“坏的时候怎么表现”

### 已有

- 非流式请求有指数退避重试；流式请求在首个 token 前允许重试。
- Responses → Chat Completions 的协议 fallback。
- 流式读超时、SSE heartbeat、per-turn cancel token。
- 取消/完成事件按 turn token 绑定；Journal 按语料指纹过滤。
- trace 里已有 provider/工具/步骤/usage 的细粒度事件。

### 缺口（按优先级）

**P0 — 直接对应“忽然断了”**

- **Turn 幂等**：客户端没有 `turn_id` / `Idempotency-Key`。POST 超时后重试，
  可能创建第二条 turn；如果第一条其实已完成，就会重复计费、重复写入。
- **SSE 续传**：没有 `Last-Event-ID`，没有 per-turn event buffer。首个 delta
  之后连接断开，前端只能报“连接断了”，不能从断点继续；服务端线程还在跑，
  但用户看不到后续。
- **总 deadline**：`urllib` 的 timeout 是 socket 读超时，不是整条请求的
  deadline；provider 慢慢滴 token 时，60s/120s/360s 都可能被拖过。
  `BOOKFRIEND_QUOTE_TIME_BUDGET_S` 只在 step 边界检查。
- **取消不够快**：`/cancel` 最多等 8s worker settle；provider 调用中的取消
  要等当前 step 结束。用户点“停止”后仍可能长时间有“停止”按钮。
- **服务重启丢 turn**：worker 在内存线程里；进程重启后，正在生成的 turn
  没有持久状态，用户只看到旧消息或半截本地状态。

**P1 — 生产级故障行为**

- **熔断/健康状态**：没有 per-provider/model circuit breaker；连续 429/5xx
  仍会按重试策略继续打。
- **真正的 fallback**：目前只换协议，不换 provider/model；主 provider 整体
  不可用时没有第二条路。
- **错误分类**：错误大多变成一句“连接断了/请求失败”；没有区分
  rate limit、timeout、provider unavailable、stream interrupted、
  content filter、tool error。
- **可观测性**：有 trace，但没有 SLO 指标（TTFT、p95、错误率、重试率、
  fallback 率、每轮成本）和统一 dashboard；没有 OpenTelemetry span。
- **故障注入/chaos**：没有 fake provider 来稳定复现 timeout、429、500、
  半截流、畸形 SSE、重复 tool call。
- **安全边界**：网页/Wiki 内容进入 prompt 的注入风险、日志中的密钥/正文
  泄漏、kill switch、限流都还没有系统化。

**P2 — 规模/多用户才需要**

- Durable execution（Temporal/队列/checkpoint）。
- 多租户、配额、计费、Kubernetes、GPU serving。这个项目当前不需要为了
  “像招聘 JD”而引入。

### 右尺寸方案

不引入 Temporal/K8s，先用单机可验证的可靠性层：

1. `turn_id`（客户端 UUID）+ `Idempotency-Key`；session JSONL 记录
   `turn_id`，重复 POST 返回已有 turn 或 attach 到进行中的 turn。
2. Per-turn event log（有界 ring buffer + sequence id）；SSE 支持
   `Last-Event-ID`，断线重放；完成后的 turn 可以只返回终态。
3. `BOOKFRIEND_TURN_DEADLINE_S` + `BOOKFRIEND_FIRST_TOKEN_DEADLINE_S`；
   provider 层用 total deadline，不只是 socket timeout。
4. Provider circuit breaker + 第二模型 fallback（至少同 provider 的第二个
   model；如果能力允许，再跨 provider）。
5. 错误 taxonomy + 前端状态：`timeout / rate_limited / unavailable /
   stream_interrupted / tool_error / content_filter / cancelled`。
6. 结构化 metric 事件：TTFT、总时长、step 数、tool 数、重试、fallback、
   token、成本；先写 JSONL，再加轻量 dashboard。
7. Fake provider + Playwright：模拟断流、429、500、半截 SSE、重复请求；
   每次改动跑一遍。
8. 评测：主问题 + 10–15 个按意图分类的问题；记录立场、引用、工具数、延迟；
   作为 regression baseline，不做 pytest 验收。

## 前端：不是“换个皮”，是重建工程骨架

### 视觉审计（来自当前截图）

- **阅读列太宽**：正文横跨约 60+ 汉字，长段落像一堵墙；阅读舒适区应在
  35–45 汉字，最大宽度约 680–760px。
- **输入框是页面最强的边框**：composer 像一张表单，发送按钮是另一个描边
  方块；主操作不明确，视觉焦点被输入框抢走。
- **停止状态重复三遍**：“（已停止）”“这次已停止。”“已停止。这个问题还没
  答完。” 用户看到的是系统在重复自己，不是精致的收尾。
- **会话侧栏不可用**：40+ 会话，大量同名标题，只有“0 轮/1 轮”；没有时间、
  摘要、分组、搜索、重命名/删除。回访用户找不到上次的对话。
- **书架页主次倒置**：已有书时，巨大的上传 dropzone 仍在首屏，书架在下方；
  回访用户要先滚过上传区才能继续读。
- **字体栈不稳**：`Inter` 是通用 AI 感字体，Windows 上常回退到 Segoe UI；
  中文阅读回退到 SimSun，屏幕质感不稳定。
- **头像/空态/加载**：助手“书”字小方框像占位符；空态和等待态大面积留白，
  没有 skeleton、进度叙事或时间感。
- **移动端未作为一等公民**：需要 360/390/768 三档重排；抽屉、键盘、安全区、
  长标题、横向溢出都要单独验。

### 工程审计

- `ChatView.tsx` 约 1620 行，`styles.css` 约 1866 行；UI 状态、流式协议、
  会话加载、引用抽屉、错误处理都堆在一起。
- 没有 router：会话/引用没有 URL，刷新、前进后退、分享都弱。
- 没有 server-state 层：`fetch` + 手写 loading/error/race guard，容易回归。
- 没有 ESLint/Prettier/Stylelint、Vitest/RTL、Playwright、Storybook、
  visual regression；只有 `tsc -b && vite build`。
- 没有 design token 体系（只有少量 CSS 变量）、没有组件 API、没有图标系统。
- 没有 error boundary、Web Vitals、前端错误关联 `request_id`。
- Bundle 目前不大（reader JS 约 82KB gzip），但单 chunk；长会话列表/长回答
  没有虚拟化/隔离渲染，流式 delta 会触发整页 React 更新。

### 重写原则

- **保留纸墨书卷气**：暖纸、墨色、朱砂、serif 阅读。不要换成蓝色 AI SaaS
  皮肤；那会丢掉产品身份，也会变成另一种“AI 味”。
- **借 DeepSeek 的克制，不借它的皮**：一个主操作、大留白、低对比表面、
  精准间距、少量柔和层次、一个协调的动效时刻。
- **先设计系统，再写页面**：tokens → primitives → feature components →
  pages；不要先堆页面再补一致性。
- **每个状态都要设计**：loading / empty / error / offline / reconnecting /
  cancelled / stale / long content / mobile keyboard。
- **工程化是验收的一部分**：路由、状态、测试、a11y、性能预算、视觉回归
  都要在“重写完成”的定义里。

### 建议栈

- React 19 + Vite + TypeScript strict（保留）。
- React Router（深链）；TanStack Query（server state）；流式 turn 用
  `useTurnStream` reducer/hook，不把 SSE 状态塞进页面组件。
- Radix UI primitives（Dialog/Drawer/Tooltip/Menu）保证键盘和焦点行为；
  样式用 CSS Modules + design tokens（或 vanilla-extract），不套默认主题。
- Vitest + Testing Library；Playwright E2E + 视觉快照；axe/Lighthouse CI；
  ESLint + Prettier + Stylelint。
- 路由级 code split；长会话列表虚拟化；消息行 memo；流式文本只在叶子组件
  更新；Markdown 渲染用 `useDeferredValue` 或 worker（如果测量需要）。

## 招聘信号（用来校准，不是照抄）

AI reliability / LLM platform 岗位反复出现：

- timeouts、retries with backoff、circuit breakers、fallbacks、idempotency、
  graceful degradation；
- durable execution / partial failure recovery / infinite-loop detection；
- OpenTelemetry / Langfuse / LangSmith / Arize，SLO、error budget、TTFT、
  tokens/sec、cost per request；
- eval CI（promptfoo/DeepEval/RAGAS/OpenAI Evals）、drift/hallucination
  alerts、shadow traffic/canary；
- multi-provider routing by latency/cost/capability；structured output
  validation；incident response。

Frontend 岗位反复出现：

- design systems、component API、accessibility/WCAG、keyboard/focus；
- Core Web Vitals、bundle budgets、rendering strategy、cross-browser；
- testing（Playwright/RTL）、build tooling、CI、visual regression；
- 与 design/PM 合作，能对不合理的需求说“不”。

对本项目：不要为了 JD 关键词上 K8s/Temporal；把上面这些拆成单机可验证的
最小实现，才是工程判断。

## 分阶段计划

### Phase 0 — 冻结当前行为（1–2 天）

- 把主问题 + 取消/重试/引用/断线作为 Playwright smoke。
- 记录当前 baseline：TTFT、总时长、tool 数、quoted 数、console error。
- 给现有 reader 关键状态截图（空、加载、长回答、错误、取消、移动端）。

验收：重写前后可以自动对比；不靠记忆判断“变好了没有”。

### Phase 1 — AI 链路 P0（3–5 天）

- [x] `turn_id` 幂等 + per-turn event log + SSE `Last-Event-ID` 续传。
- [x] 总 deadline（provider 层按绝对 deadline 截断）+ 强制收尾 grace。
- [ ] first-token deadline（当前由 stream idle timeout 覆盖）。
- [x] 取消立即返回，worker 在后台 settle；前端乐观停止（实测 21ms）。
- [x] 错误 taxonomy + 前端恢复文案。
- [ ] provider 静默时的连接级取消（目前等 stream idle timeout）。
- [ ] Fake provider 故障注入 + Playwright 断线/重连（已有临时 SSE/浏览器
  探针，未固化成 CI）。

验收：流中断后能从断点续上；重复 POST 不产生第二条 turn；provider 卡死不会
超过配置 deadline。

证据：`docs/AI_RELIABILITY_ITERATIONS.md`。

### Phase 2 — AI 链路 P1（3–5 天）

- [x] circuit breaker + 第二模型 fallback。
- [x] 结构化 metric（`GET /api/metrics`：TTFT、p50/p95、重试、fallback、
  token、circuit 状态、最近 20 轮）。
- [ ] 评测 baseline：10–15 个问题，按事实/引用/人物判断/比较/情节/元问题分类。
- [ ] 安全：网页内容隔离、日志脱敏、kill switch。
- [ ] fake provider 故障注入固化成 CI。

验收：主 provider 返回 429/500/断流时，用户看到明确状态，且有一次可用的
fallback；trace 能回答“这次为什么慢/为什么失败”。

证据：`docs/AI_RELIABILITY_ITERATIONS.md`（真实跨 provider fallback：主
MIMO 不可达时 fallback DeepSeek 9.5s 回答；熔断后 5.3s 跳过主模型）。

### Phase 3 — 前端地基（3–4 天）

- [x] 设计 tokens（颜色、字阶、间距、圆角、阴影、动效）。
- [x] `ui/` primitives + 状态页（Modal/ErrorBoundary/icons）。
- [x] Router + TanStack Query + `useTurnStream`。
- [x] 布局/阅读列/composer 骨架；旧 reader 行为在新骨架上通过。
- [ ] Storybook/状态页库。
- [ ] Playwright + 视觉快照 + Lighthouse/axe CI（当前是手工浏览器 + Lighthouse）。

验收：所有现有 reader 行为在新骨架上通过；没有视觉回归；a11y >= 95。

### Phase 4 — 前端视觉重写（5–8 天）

- [x] 书架、会话侧栏、聊天阅读列、composer、narration/tool 状态、引用抽屉、
  空/加载/错误/断线/移动端第一版。
- [x] 390 / 768 / 桌面截图自评第一轮，修掉阅读宽度、composer 重边框、停止
  三连、会话墙、书架主次、移动端提示和助手标记。
- [x] 边查边说（旁白）开关：localStorage 持久化；关闭后丢弃工具前短句、
  加 no-preamble prompt，保留工具状态与引用。
- [ ] 1440 专项截图 + 长内容/键盘/reduced motion 全状态。
- [ ] 视觉回归快照和交互 E2E。
- 视觉方向：纸墨 editorial + DeepSeek 的克制；不做蓝色渐变 AI 皮肤。

验收：用户能在 3 秒内看懂“这是什么、下一步做什么”；首屏主操作唯一；
长回答阅读不累；停止/重试/断线不重复说话；移动端无横向溢出。

证据：`docs/FRONTEND_REWRITE_BRIEF.md`。Library Lighthouse 100/100/100；
chat a11y/best-practices 100；初始 JS ~93.9KB gzip + 按路由拆分。

### Phase 5 — 问题链（与用户讨论同步）

- 从真实 session 里提取问题，按意图分类；记录用户追问路径。
- 把用户讨论整理成“题目链”：一个主问题 → 3–5 个自然追问 → 期望证据。
- 用这些题目做 reader regression 和产品演示。

验收：题目链来自真实讨论，不是人工硬编的“50 字/是否剧透”测试。

## 不做什么

- 不为了“像大厂”引入 Kubernetes/Temporal/微服务。
- 不把前端换成默认 Tailwind/ shadcn 主题；那会制造另一种 AI 味。
- 不用 pytest 作为产品验收；pytest 只做底层回归。
- 不重写后端 agent 核心；先加可靠性外壳，等行为稳定再拆模块。
- 不在没有 baseline 的情况下大改视觉。

## 调研来源（示例）

AI 可靠性/招聘信号：

- <https://www.devopsschool.com/blog/llm-engineer-role-blueprint-responsibilities-skills-kpis-and-career-path>
- <https://www.jobleads.com/us/job/ai-reliability-observability-engineer-llmops-remote--united-states--e1e46b17a74c1e8d610748dac44f372e7>
- <https://myinternships.in/jobs/arcana-analytics-is-hiring-senior-ai-engineer-inference-and-agent-systems-bengaluru-cba1ff>
- <https://next-gen.cloud/llm-api-reliability-retries-timeouts-rate-limits-fallbacks-idempotency>

前端工程/招聘信号：

- <https://beon.tech/blog/front-end-developer-job-description>
- <https://www.weekday.works/post/frontend-engineering-job-description>
- <https://www.kore1.com/frontend-developer-job-description-template>
- <https://github.com/orgs/recodehive/discussions/971>
- <https://saascity.io/blog/stunning-frontend-designs-vibe-coding-avoid-ai-slop>
- <https://www.deepseek.com/>

## 待确认

1. 前端方向：保留纸墨书卷气 + DeepSeek 的克制（推荐），还是更接近
   DeepSeek 的冷色极简？我倾向前者。
2. AI 链路第一刀：先做 `turn_id` 幂等 + SSE 续传 + 总 deadline（推荐），
   还是先做 circuit breaker / fallback？
