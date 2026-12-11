# V1-10b：旧数据迁移 + cutover / 删除

> 状态：Round 7 修复完成，A/B/C 复验收敛（2026-12-12）；C1–C9 PASS，C10 由 `V1-10b-trace-provenance.json` 与刷新后的 `V1-10b-evidence.json` 补齐；代码 commit `dc63ba3`，945 passed/4 skipped；证据在该 commit 的干净树重生成；Round 5/6 阻塞已修（D-74~D-82），Round 7 修复 journal 逐 turn 指纹（D-86）与探针冻结（D-88），并重写 concurrency 为 6 屏障探针 + 13 pytest。
> 事实来源优先级：DSH 源码 > wiki > 404 > 代码现状。DSH pin `da0d9842537f4ce472691d53ad9467eaa5a0b0a8`。

## 1. 目标

1. 全部保留会话（active `data/library/*/sessions` 3 份 + 2026-12-10 cleanup 归档 95 份，共 98 份）可读：旧 JSONL 作为只读档案，首次打开时一次性导入新事件日志（读旧写新，不做双向同步）；归档只在临时库验证、不回灌生产（D-60）。
2. 生产聊天切到 harness：浏览器提交的问题经 `/api/harness/sessions/{id}/messages` 进入 AgentLoop（真实 provider/tools/prompt），事件日志成为唯一事实源；旧 `TurnRuntime` / `SessionMeta` / `SessionStore` 聊天路径 / `novel_harness.llm` 客户端 / `BookPage` / `useTurnStream` / 旧 SSE 路由删除。
3. 新旧对照产物：`migration/shadow-diff.md` 逐项关闭；全部保留会话的旧/新 transcript parity 快照（不是抽样）；一个真实问题从浏览器穿透到后端 Journal/usage/trace。
4. LLM 唯一路径：所有仍在生产使用的 LLM 调用（聊天、librarian、wiki 校验、prior 选择、评测、book-map、profile、web search）都经 harness LLM runtime 或其 compat 门面；旧 `novel_harness/llm.py` 删除。

## 2. 非目标

- 不重写领域知识/检索算法（Book/BookMap/Knowledge/Reader journal 保持原实现，只换调用壳）。
- 不新增 Team/Goal/SQLite/多租户；不把子代理改为异步 UI（research 工具保持同步等待，异步 notice 已由 V1-08 提供但本阶段不改 UX）。
- 不在本阶段移植旧 loop 的答案质量重写策略（去谄媚开头、forced-quote 重写、仅计划重试、段落去重）——登记为 shadow-diff 项，owner=V1-11（见 D-52）。引用抽取/引用面板必须保留。
- 不迁移旧 `turn_snapshot` 草稿为完整回答：悬挂轮次只以 ignorable `legacy/pending-turn` 保留并在导出时回写（D-69），不进入 transcript。

## 3. Wiki 主张（初始可信度）

| 页面 | 主张 | 初始可信度 |
|---|---|---|
| 17-migration-saas.md:87 | 新代码只写 `harness/`、`domain/`、`app/`，不往 `agent.py`/`server.py` 加业务 | 高（【判断】，与 404 一致） |
| 17:88-89 | 影子写有截止日；读旧写新，不做双向同步 | 高（【判断】） |
| 17:90-92 | UI 后切换；每阶段可回滚；删除是交付物 | 高（【判断】） |
| 17:144-147,296-300 | 旧 `turn_start/turn/turn_snapshot/compaction/pending_ask` → 新事件映射 | 中（本仓库旧格式需逐字段核对） |
| 17:145,305 | 旧 trace 只保留 `legacy/trace`，不进入模型历史 | 高（与 DSH 工具事件语义一致） |
| 17:204-208 | 影子模式比较 answer/citations/tool trace/usage/status，差异进 `migration/shadow-diff.md` | 高（【判断】） |
| 17:242-255 | Phase 3 退出：旧 `BookPage`/`useTurnStream` 删除；无 effect 同步本地 messages | 高 |
| 17:428 | 旧 turn 丢 tool 细节：标 legacy，不伪造；只保证 transcript/citations | 高 |

## 4. DSH 源码证据

| path | line | 片段 | 说明 |
|---|---|---|---|
| `packages/session/session-persistence-jsonl/src/index.ts` | 342-380 | `JSONL Session persistence with historical-format migration` / `migrationPreparations` | DSH 旧格式迁移是持久层职责，准备阶段可 join，失败中止 |
| `packages/session/session-persistence-jsonl/src/migration-verifier.ts` | 110-126 | `verifyCurrentGenerationInWorker(... expectedId, expectedEventCount, expectedPrefix)` | 迁移后必须校验 id/事件数/前缀 generation |
| `packages/session/session-persistence-jsonl/src/lease.ts` | 1-19 | 写所有权 lease；死亡即释放 | 单进程 lease 语义沿用 V1-01，迁移/写入同一 session 只能一个 writer |
| `packages/core/session/src/surface.ts` | — | surface append/replace + sourceEventSeqs | 旧 history 不可无损还原时不伪造 replace（D-53） |
| `packages/core/session/src/session.ts` | 24-47 | event-sourced append-only log | 新日志为唯一事实源 |

## 5. 与 wiki 的差异（登记 DECISIONS）

1. **D-51 迁移触发方式**：不写一次性离线迁移脚本后删除旧数据；改为“旧 JSONL 只读保留 + 首次 open 导入新日志”。理由：wiki 要求读旧写新与每阶段可回滚；旧文件是不可回退的原始证据。
2. **D-52 parity 口径**：transcript/citations/ask/status 必须 parity；旧 loop 的答案质量重写不复刻（无 durable 中间态可迁移，且属于 V1-11 conformance 的 policy 层）。差异逐条进 shadow-diff，不静默。
3. **D-53 compaction 导入**：旧 `compaction` 记录导入为 log-only `compaction/start|summary|end` + ignorable `legacy/compaction`，**不**伪造 surface replace。理由：旧 `history` 是无 seq 来源的事后数组，伪造 shadow 集合会破坏 append-only 审计；导入后由新压缩引擎按需重压。
4. **D-54 LLM 唯一路径**：`novel_harness.llm` 全量删除；非 AgentLoop 调用改用 `harness/llm/compat.py`（薄门面，底层只有 LlmRuntime）；provider 原生 web search 移到 `domains/web.py` 的独立非流式客户端（DSH adapter 不支持原生工具透传，本阶段不扩 runtime）。
5. **D-55 引用承载**：引用不进 provider 消息 schema，附着在 `assistant/message.message.citations`（现有校验允许附加字段，模型历史重建只读 role/content/source）；不新增 projection key。
6. **D-56 旧 endpoint 删除**：V1-10b S10 前删除旧聊天/会话 SSE/续流/取消端点；只保留 book/knowledge/ingest 与 journal。`GET /api/sessions/{id}` 由 harness 投影端点替代。

## 6. 设计契约

### 6.1 生产运行时（`src/bookfriend/app/`）

```
app/
  __init__.py
  runtime.py     ProductionHarness + BookSessionRuntime
  legacy.py      旧 JSONL 导入 + parity 计算
  citations.py   tool/result -> EvidenceSpan -> citations
  research.py    SubagentRuntime 装配 + research 工具
  routes.py      submit/cancel/book-session 路由 + harness router 挂载
```

- **进程级**：`ProductionHarness` 持有 `LlmRuntime`（按 `MODEL_ALIAS`/provider 注册 Responses 与 Chat 两个 adapter，provider id 分别为 `<name>`、`<name>-chat`）、`JsonlSessionPersistence`（root=`data/harness/sessions`）、`HarnessSessionService`、`SessionIndex`（header.metadata，无 SessionMeta 类）。
- **会话级 `BookSessionRuntime`**：每个打开的 session 一个：
  - `JsonlSessionHandle`（write）+ `Session`；
  - `BookTools`（Book/WebSearcher/Usage/Memory/BookMap/Knowledge/profile_update/research_runner）；
  - `ToolRegistry` + `DomainPackRegistry.mount(tools, prompt)`（novel pack，11 工具 + prose/context/tool_order）；
  - `SystemPrompt(default_text=旧 _system_prompt 等价文本)`；每轮 submit 前用同名 section `novel-system` 更新（最新胜出）并把账本/立场注入 `PromptContext novel-turn-state`（runtime-context，只进模型不进 transcript）；
  - `AgentLoop`：同一进程级 LlmRuntime；`compaction=BasicCompactionEngine`（summarizer 走 harness runtime）；`token_meter`；pre/post/turn_stopping 钩子；`AgentHandle`；
  - `SubagentRuntime`（同一 persistence；children 继承 loop/tools；bookId 由父 session header 传递）。
- **提交**：`POST /api/harness/sessions/{id}/messages {text, clientMessageId?}`；`clientMessageId` 作为 user/message 的 id 落账，供前端乐观消息对账：
  - 校验 session 所属 book；若 `pendingAsk` 存在先 append `ask/resolved`；
  - 若 `activeTurn` 非空返回 409；
  - 更新 prompt section/context（profile/reader/prior/wiki 导航文本，与旧 `_system_prompt` 对齐）；
  - `agent.followup(new_user_message(text))`；返回 `{accepted:true}`。
- **取消**：`POST .../cancel` → `agent.cancel(AgentCancelCause("user"))`；旧行为保留已产出草稿并结束 turn（reason=aborted），不发 ask。
- **新建/列举**：`POST /api/harness/books/{book_id}/sessions`（header.metadata: `bookId/title/corpusFingerprint/createdAt`），`GET /api/harness/books/{book_id}/sessions`（sessionList 投影 + header 过滤；含 `updated_at/status/title/message_count/answered_count/turn_count/bookId`）；`DELETE /api/harness/sessions/{id}`（运行中的 turn 返回 409；删除新日志 + 写 `<id>.deleted` 墓碑；旧 JSONL 保持只读，bootstrap/列举跳过墓碑，D-63）。
- **导入时机**：`ProductionHarness.bootstrap()` 在启动时导入全部 active legacy 会话；bootstrap 之后新出现的 legacy 会话在 `open_runtime`/`journal_entries` 首次访问时按需导入（`_ensure_imported` 串行化并发导入）；新旧文件都不存在 → NOT_FOUND。

### 6.2 旧 JSONL 导入（`app/legacy.py`）

输入：`SessionStore.records()` 与 `SessionMeta.to_dict()`；输出：`create(SessionHeader(...), seed_events=...)`。

| 旧记录 | 新事件 | 说明 |
|---|---|---|
| `turn_start` | `turn/start {turn, turn_id}` | turn 序号按最终 turn 记录顺序；`turn_id` 保留 |
| `turn`（ok/ask/failed） | `user/message` + `assistant/message` + `turn/end completed` | question → user text；answer 或 ask.question → assistant text；ask 附 `assistant.message.citations=[]` 并 append `ask/request`；ask/failed 额外写 `reason.legacyStatus` 与 ignorable `legacy/turn` 供导出还原，旧读面状态仍为 completed（D-74） |
| `turn`（cancelled/error） | `turn/start` + ignorable `legacy/turn`（question/answer/status/error/citations/storedCitations）+ `turn/end aborted/error` | 旧读路径 `messages()` 隐藏这些 turn；文本保留在 legacy 事件、导出用 storedCitations 还原原始引用；隐藏 turn 不发 `ask/request`，有 question 时仅 `ask/resolved`（D-61/D-68） |
| `turn`（status=interrupted/refused） | 可见 user/assistant 消息 + `turn/end interrupted` 或 completed+`reason.legacyStatus` | 旧读路径显示它们且计入 answered；interrupted 读面为 interrupted、refused 读面为 refused；导出写回原 status 与 error（D-70/D-71/D-74） |
| `turn`（指纹与当前书不一致） | 同 cancelled/error 的 hidden 处理，`turn/end completed` | 旧 `messages()`/`_turn_citations` 对过期 turn 隐藏/返回空（D-61） |
| `turn` 的 `citations` | `citation/attached`（仅可见且有 assistant 消息时）；否则留在 `legacy/turn` | `storedCitations` 原样保存；`citation/attached` 同时写规范化 `citations` 与原样 `rawCitations`，读面/导出优先原样值，回滚不注入 `end`（D-61/D-71/D-77）；无 messageSeq 不伪造 |
| `turn` 的 `observed_spans` | `citation/attached.observedSpans` 或 `legacy/turn` | 旧字段兼容；可见 turn 即使 citations 为空，只要 `observed_spans>0` 也写 `citation/attached` 以支持导出（D-75） |
| `turn_start` 无终态 + snapshot | 仅 ignorable `legacy/pending-turn`（turn_id/ts/question/完整 snapshot） | 旧 `messages()` 不显示该轮、也不计入 turns/answered；导出按原字段写回 `turn_start`+`turn_snapshot` 并回填 meta.active_*（D-69/D-76，Round 6 保真 status/status_text/process/last_event_seq/elapsed_ms） |
| `turn.tool_trace` / `trace` | ignorable `legacy/tool`、`legacy/trace` | 不进入模型历史；journal 从 legacy/tool 读工具名 |
| `compaction` | `compaction/start` + `compaction/end` + ignorable `legacy/compaction` | log-only；旧 history 无 seq 来源，不伪造 shadow 集合，新引擎按需重压（D-67 修正 D-53） |
| `SessionMeta.pending_ask` | `ask/request`（尾部） | 若最后一个 turn 已是 ask，则不重复 |
| `history` 字段 | 锚点 turn/compaction 的 history 中 user/assistant/system/developer 写成对应消息事件（system 用 turn/step/message，developer 用裸 message；其他角色入 `legacy/history`）；锚点前 turn 只留 `legacy/turn` 计数 | 等价旧 `messages()` 的 history 覆盖语义；system 摘要保留为模型可见消息；导出把 history 与 compaction 记录写回锚点以保持回滚读面一致（D-68/D-71） |

- `source`：导入的 assistant 消息 `source={kind:"model",provider:"legacy",model:"legacy"}`；user 消息不加 source。
- 时间：`event.time` 用旧记录 `ts`（ISO→ms），缺失用 `created_at`。
- 导入完成写一个 `legacy/import` 事件（ignorable，data: version/source file/sha256/turn count），幂等判断以新日志存在为准。
- 旧文件先复制到 `data/backups/legacy-sessions-<date>/` 再导入；导入失败不写新日志（临时文件+rename）。

### 6.3 新 turn 的引用与 ask（`app/citations.py` + hooks）

- `post_execute(execution, result)`：若 `result.value` 为 `{"ask": {...}}` → 记录 `ask_by_turn`，返回 `PostToolDecision(concludes_turn=True)`；否则 `None`。
- `turn_stopping_hook(session, turn)`（在 assistant/message 之后、turn/end 之前触发）：
  1. 收集本 turn 的 `tool/call`+`tool/result`，还原 `(name,args,observation,value)`；
  2. `spans_from_observation` → `mark_quoted(answer 引用文本)` → `rank_spans_for_answer(limit=12)` → `citations_from_spans(text_limit=500)`（复用 `bookfriend.evidence`，与旧 `_citations_from_trace` 同算法）；
  3. append **log-only 事件** `citation/attached {turn, messageSeq, citations, observedSpans}`，`messageSeq` = 本 turn 最后一条 `assistant/message` 的 seq；若本 turn 无 assistant 文本则跳过；
  4. 若 `ask_by_turn` 有值，append `ask/request {question, options}`。
- `TranscriptProjection` 保持 append-only；`view` 时按 `messageSeq` 把 citation 合并进对应 transcript entry 的 assistant `message.citations`，不新增 projection key，不写 surface replace。
- 导入侧同样在 assistant/message 之后 append `citation/attached`（有旧 citations/observed_spans 时），保证新旧读取路径一致。
- 前端从 transcript 的 assistant message 读 `citations`（投影合并后）。

### 6.4 研究子代理

- 修改 novel pack：`NovelToolSpec.run(host, args, ctx)`，`_run_research` 调 `host.research(question, focus, ctx)`。
- `BookTools.research(question, focus, ctx)`：`ctx.agent` 必须存在；`SubagentRuntime.start_activation(SubagentActivationSpec(parent=ctx.agent, label="research", prompt=(text task+guruide), delivery="caller", tool_filter=("list_chapters","search_text","read_chapter","stats","book_memory","wiki_search","wiki_get"), agent_options=parent options))` → `activation.wait(timeout=旧90s)` → 组装 `{brief,status,tool_trace:[],usage:...}`；超时/失败返回 `available:false/note`；完成后 dispose。
- 子代理的 completion notice（parent delivery）不启用，避免与同步结果重复；V1-11 再评估异步研究 UX。

### 6.5 LLM compat 与 web search

- `harness/llm/compat.py`：`ChatClient(provider: ProviderConfig, model: ModelSpec)`，方法 `.chat(messages, *, tools=None, tool_choice=None, max_tokens=None, temperature=0.2, extra_body=None, on_delta=None) -> LLMResponse`。
  - 组 `RequestMessage`（system/user/assistant(+tool_calls)/tool），tool dict→`ToolSchema`（仅 function 类型）；
  - `LlmRuntime.stream(GenerateOptions(provider=<alias>, model=<model>, ...))` 聚合 Text/Reasoning/ToolCall/Usage/Finish；`annotations` 仅 Chat/Responses provider 返回时透传（compat 不用于原生 web search）；
  - `LLMResponse`/`ToolCall` 定义迁入此模块；`llm_counters()`/`circuit_snapshot()` 保留兼容形状（harness runtime 无 circuit breaker，返回零/空，指标命中率字段由 runtime 事件另行统计）。
- `domains/web.py`：`WebSearcher(provider: ProviderConfig, model: ModelSpec, usage)` 非流式 POST（deepseek `deepseek_web_search/deepseek_read_url`，mimo `web_search`），解析 `choices[0].message.content/annotations`，写 usage；与旧 `WebSearcher` 输出形状一致；不含 circuit breaker/重试（与旧 `make_client` 非 resilient 路径一致）。
- 更新 imports：`agent.py`、`claims.py`、`verify.py`、`evaluation.py`、`librarian.py`、`metrics.py`、`prior_selection.py`、`profile.py`、`server.py`、`tools.py`、`usage.py`；删除 `src/novel_harness/llm.py`。`claims.py`/`verify.py` 保留但只被旧 agent 引用；旧 `BookFriendAgent` 在聊天 cutover 后不再服务聊天，但 knowledge eval/prior 路径仍由 `server.py` 按其自身的 compat LLM 组装实例化，保留到 V1-11 再迁移/删除（D-57）。

### 6.6 前端 cutover

- 新 `web-next/src/features/harness/HarnessBookPage.tsx`：
  - 左栏复用 `SessionSidebar` 语义（book 信息、会话搜索/分组、新对话、删除），数据来自 harness session list；
  - 主区复用 `HarnessChatPage` 的 projection runtime（store/transport/useSessionRuntime），消息渲染复用 `RichText`，引用按钮打开 `CitationDrawer`；
  - pendingAsk 渲染为选项/输入条；提交即下一轮；
  - 支持 `?session=` 直达、刷新恢复、错误 banner、停止按钮。
- 路由：`/books/:bookId` 与 `/books/:bookId/sessions/:sessionId` → `HarnessBookPage`；`/harness/:sessionId` 保留（无侧栏）。
- 删除：`features/chat/BookPage.tsx`、`features/chat/useTurnStream.ts`、`api.ts` 中旧会话/消息/SSE 函数与类型（保留 book/knowledge API）、`types.ts` 对应类型；`App.tsx` 旧 lazy import。
- 前端 `conversation()` 扩展：assistant message `citations`/`observedSpans` 透传；`Citation` 类型移到 harness contract 或复用 `types.ts`。

### 6.7 服务端 cutover

- `server.py`：
  - 启动时创建 `ProductionHarness` 并 `app.include_router(create_harness_router(production_harness.service))` + `app.include_router(create_production_router(production_harness))`；不挂 `SubagentControlService`/`JobControlService`（生产聊天只有同步 research 工具，控制面证明留在 V1-08b/V1-09b，D-64）；
  - 删除旧聊天路由：`POST /api/sessions/{id}/messages`、`POST .../cancel`、`GET .../turns/{turn_id}/stream`、`GET /api/sessions/{id}`、`POST /api/sessions/{id}/compact`、旧 SSE helpers、`TurnRuntime` 全局、`_active_turn*`、`_turn_snapshots`；
  - 删除 `POST/GET /api/books/{id}/sessions` 旧实现，改由 harness 路由；`DELETE /api/sessions/{id}` 改由 harness 路由；
  - 保留 book CRUD/ingest/knowledge/journal/chapters/metrics/health；journal 读取改从事件日志派生（旧 journal 文件保持只读兼容）。
- `turns.py` 删除；`session.py` 删除（迁移读取搬到 `app/legacy.py` 的最小 reader）；`sessions.py` 的 `SessionMeta/SessionManager` 删除，Library/BookRecord 保留。
- 旧 `agent.py`：聊天路径不再 import；knowledge eval/prior 路径仍由 `server.py` 按 D-57 保留实例化，文件保留到 V1-11 再迁移/删除。
- `novel_harness/llm.py` 删除；`novel_harness` 其余（book/config/ingest）保留。
- 回滚：旧聊天/SSE 路由已在 S4 cutover 删除（D-72），不能按开关切回；回滚 = git revert + 旧 JSONL 全程未改（D-58），数据回滚用新日志→旧 JSONL 导出（D-71）。

## 7. 验收标准

1. **全部会话 parity**：98 份旧会话（3 active + 95 cleanup 归档）逐一验证；active 导入生产库，归档导入临时库；`V1-10b-parity.json` 已 98/98 通过。快照断言：
   - transcript 的 `(role,text)` 序列与旧 `SessionStore.messages(corpus_fingerprint, fallback)` 完全一致（ask 的 assistant 文本 = ask.question；cancelled/error 与指纹过期 turn 按旧读路径隐藏，文本保留在 `legacy/turn`，D-61）；
   - 每 turn citations 与旧 `_turn_citations`（状态/指纹过滤 + stored 或 trace 派生）逐字段一致（数量、chapter/line/end/text/kind/quote_hash）；
   - turn 数/answered 数与旧 `len(store.turns())`/`_answered_count` 一致；`sessionList.title/status` 与旧 meta/turns 一致；`message_count` 按 D-61 采用 DSH 消息计数（含工具结果），不再等同旧 meta 的 turn 数，parity 以 turnCount 比较；
   - pending_ask 一致；interrupted turn 数量一致。
   产物：`V1-10b-parity.json`（每 session pass/fail + diff 摘要）。
2. **shadow-diff 关闭**：live shadow（同一真实问题，旧 `BookFriendAgent.run_question` vs 新运行时，同一 provider/model/temperature）比较 answer 指纹/citations 数量/tool trace/usage/status；`scripts/v1_10b_shadow.py` 记录两侧 usage（形状不同按 D-52/D-62 不判等，缺记录即 open）；结构性差异逐条解释；`docs/dsh-wiki/migration/shadow-diff.md` 无 open 项（允许 documented divergence，必须写明理由/owner）。
3. **生产 cutover**：真实浏览器提交一个问题，后端事件日志出现 user/message→（tool/call/result）→assistant/message→turn/end，citations 投影非空（若问题要求原文），`/api/health`、mux 正常；刷新/两标签一致；取消可用；research 工具返回子代理结果。当前 `scripts/v1_10b_browser.py`（script-ws）已通过；真实浏览器 UI 检查在 S9 执行并落盘（未完成前不得宣称 §7.3 全绿）。
4. **删除审计**：`rg "TurnRuntime|SessionMeta|useTurnStream|novel_harness.llm|/api/sessions/.*/messages|_sse\("` 在生产代码为 0（迁移/测试/历史文档除外）；DELETE-LIST 全部勾选或登记延期。
5. **回归**：全量 pytest（含新测试）、ruff、evidence audit 0 漂移、前端 npm test/build/lint、conformance seed。

## 7b. Conformance seed

- Seed：C12（`CONFORMANCE-SEEDS.md:25`）。
- DSH/wiki 场景：`17-migration-saas.md:88`（读旧写新、影子写截止）、`:204-208`（影子比较 answer/citations/tool trace/usage/status 并逐项关闭）。

| 场景 | 测试 / 产物 |
|---|---|
| 读旧写新导入幂等 + transcript/citations/ask/status parity | `tests/test_app_v1_10b_legacy.py::test_import_is_idempotent_and_parity_passes` |
| 新日志→旧 JSONL 回滚导出后再导入仍 parity（ask 文本不重复） | `tests/test_app_v1_10b_legacy.py::test_export_roundtrip_reads_back_as_legacy` |
| cancelled/error/过期 turn 隐藏但文本保留、导出可还原 | `tests/test_app_v1_10b_legacy.py::test_hidden_turns_keep_text_and_parity` |
| 隐藏 turn 不复活 pending ask（D-68） | `tests/test_app_v1_10b_legacy.py::test_hidden_turn_does_not_raise_pending_ask` |
| 仅有 snapshot 的悬挂 turn 不进 transcript、导出回写（D-69） | `tests/test_app_v1_10b_legacy.py::test_snapshot_only_turn_stays_out_of_transcript` |
| history 覆盖 transcript 且导出可回滚（D-68） | `tests/test_app_v1_10b_legacy.py::test_history_replaces_transcript_and_roundtrips` |
| history 的 system/developer 行保真（D-68） | `tests/test_app_v1_10b_legacy.py::test_history_system_summary_kept_in_parity`、`::test_history_developer_role_imports_and_parity` |
| compaction 锚点 history 导出/回滚（D-71） | `tests/test_app_v1_10b_legacy.py::test_compaction_anchored_history_roundtrips` |
| interrupted/refused 状态导入/导出保真（D-70） | `tests/test_app_v1_10b_legacy.py::test_interrupted_status_survives_import_and_export`、`::test_refused_status_parity_and_export` |
| 旧导入头缺 legacy 指纹时回滚不回退 book 指纹（D-71） | `tests/test_app_v1_10b_legacy.py::test_legacy_header_without_fingerprint_recovers_meta` |
| pending ask 在隐藏同文本 ask 后恢复（D-68） | `tests/test_app_v1_10b_legacy.py::test_pending_ask_restored_when_hidden_turn_resolved_it` |
| interrupted 状态导入/导出保真（D-70） | `tests/test_app_v1_10b_legacy.py::test_interrupted_status_survives_import_and_export` |
| 隐藏 turn 的原始引用经 storedCitations 还原（D-61） | `tests/test_app_v1_10b_legacy.py::test_hidden_turn_keeps_stored_citations_for_export` |
| 反例：缺失 assistant 消息必须 parity fail | `tests/test_app_v1_10b_legacy.py::test_parity_detects_missing_message` |
| compaction 导入为 start/end + legacy（D-67） | `tests/test_app_v1_10b_legacy.py::test_import_maps_compaction_events` |
| 删除墓碑 / clientMessageId / 原子创建 / journal 隐藏 turn / 晚到 legacy 按需导入 / 未知会话 404+忙 409 / 替换互斥与 book 缓存 / service 快照注销 | `tests/test_app_v1_10b_runtime.py`、`tests/test_internal_auth_ws.py` |
| `citation/attached` 校验与投影合并 | `tests/test_harness_v1_10b_events.py` |
| 全量 98 会话 parity（3 active + 95 归档） | `scripts/v1_10b_parity.py` → `V1-10b-parity.json`（98/98 passed） |
| live shadow 双栈对照 | `scripts/v1_10b_shadow.py` → `V1-10b-shadow.json`（status=passed） |
| 生产 cutover 穿透（HTTP+WS mux，journal/citations/tools） | `scripts/v1_10b_browser.py` → `V1-10b-browser.json`（status=passed，32 帧，journal 12 引用，answeredCount=1） |

- 非小说 fixture：全部保留会话（3 active + 95 cleanup 归档，D-60）；新增测试用临时 `BookRecord`，不依赖语料。
- 反例：任一 shadow open item（含 usage 缺记录）→ 脚本 `status=open` 且退出码 1；parity 差异 → 对应条目 fail 并写入 diff；缺失 assistant 消息触发 messages differ；指纹变化后 journal digest 不沿用旧引用（`tests/test_app_v1_10b_runtime.py::test_journal_digest_drops_stale_fingerprint`）；ask 的 assistant 文本重复 → export roundtrip parity 失败；无签名 WebSocket 关闭 1008。
- 未实现等价语义：无新增；答案质量重写属 D-52，owner=V1-11，登记在 shadow-diff 而非 seed 假装通过。

## 8. 测试计划

- 单元：
  - `tests/test_app_v1_10b_legacy.py`：导入映射（ok/ask/cancelled/error/interrupted/snapshot/compaction/tool_trace/citations/pending_ask）、幂等、损坏行、时间/源码字段、临时文件原子性；
  - `tests/test_app_v1_10b_citations.py`：tool/result→spans→citations 与旧算法等价（固定 trace 对照）；
  - `tests/test_app_v1_10b_runtime.py`：会话创建/列举/submit/cancel/ask/research/compaction 钩子；scripted adapter（无网络）；并发 submit 409；重启恢复 interrupted；
  - `tests/test_harness_v1_10b_events.py`：`citation/attached` 校验/转录合并/未知类型 fail-closed；
  - `tests/test_llm_compat.py`：messages→typed、tool 聚合、usage、错误路径（缺 key/timeout）；
  - `tests/test_web_search_domain.py`：两 provider 请求体/解析（fake transport）。
- 集成（TestClient）：harness 路由 + 生产 app；创建书会话→提交→事件→快照；删除；bookId 过滤；越权 404/403。
- parity：`scripts/v1_10b_parity.py` 对 active + cleanup 归档全部会话生成 `V1-10b-parity.json`（active 导入生产库，归档导入临时库）；测试以临时 fixture 覆盖所有分支（真实数据只读）。
- conformance seed C12（见 CONFORMANCE-SEEDS.md 与 §7b）：DSH 迁移语义（历史格式校验、lease、surface 不伪造）+ 反例（损坏 JSONL/重复 turn_id/未知事件/跨 book 访问）。
- 真实 smoke：`RUN_LIVE_LLM=1` 时 `scripts/v1_10b_shadow.py` 跑 1 个真实问题双栈对照；默认 skip。
- 浏览器：`scripts/v1_10b_browser.py`（in-app browser 或 Playwright 等价）走 `/books/:bookId/sessions/:sessionId`：发送→流式→引用→刷新→取消→research；落 trace。

## 9. Integration seams

- 暴露：`app.runtime.ProductionHarness`（create/list/open/submit/cancel），`app.legacy.import_session/parity_session`，`harness.llm.compat.ChatClient`，`domains.web.WebSearcher`，`citation/attached` 事件。
- 消费：`harness/api.fastapi.create_router`（mux/pages/snapshot/jobs/subagents）、`SessionSidebar`/`CitationDrawer`/`HarnessChatPage` 组件、`scripts/v1_10b_*`。
- 消费者证明：server.py 路由、web-next 页面、librarian/prior/eval CLI、shadow/parity/browser 脚本。

## 10. Event / metric outputs

- 新 durable：`citation/attached`（log-only，含 turn/messageSeq/citations/observedSpans）、`legacy/import`、`legacy/turn`、`legacy/turn-meta`、`legacy/pending-turn`、`legacy/history`、`legacy/tool`、`legacy/trace`、`legacy/compaction`、`legacy/record`（ignorable）。
- 指标：`/api/metrics` 保留旧形状（llm counters 由 compat 统计，circuits 空）；生产 turn 的 usage 在 `assistant/message.usage` 与 `request/header`。

## 11. 风险与回滚

- 导入错误污染新日志：先复制旧文件到 backups，再临时文件+rename；parity 失败不替换。
- 并发写：单进程 lease；submit 409；写句柄按 session 单例。
- provider 兼容：compat/web search 用真实 smoke 验证；失败时知识任务降级为错误提示，不阻断聊天。
- 回滚：旧 JSONL 全程未改；旧路由已删除、无 `BOOKFRIEND_HARNESS` 双栈开关（D-72）；回滚 = git revert 恢复旧路由（D-58），数据回滚 = 新日志→旧 JSONL 导出（D-71）。
- 删除 `novel_harness.llm` 后 CLI（librarian/prior/eval）必须仍可 `--help` 与 fake client 测试；live 默认不跑。

## 12. Wiki 反哺项

- 17 §4.1 增加本仓库映射的实际字段（citations 附着、legacy 事件名、compaction 不伪造 replace）。
- 17 §3 模块处置表更新：`session.py/sessions.py/turns.py` 已删；`agent.py` 去向 V1-11。

## 13. 审查记录

### Round 1-3（S7/S8）

- 阻塞项与修复见 404 §2.11、STATE todo 与历史 review-ledger 计划；round 4 S8 gate 当时判 zero_blocking（仅文档滞后 nit）。

### Round 4（S8 gate re-audit）

- 结论 zero_blocking；证据时间 19:54-19:55Z、98/98 parity、920 passed/4 skipped、35 帧/11 引用（当时 artifact）。

### Round 5（2026-12-12，独立审查）

- legacy 复审 blocking：最终 turn 为 `ask`/`failed` 时 `_new_status` 读 `legacyStatus`，旧 `_legacy_status` 返回 completed，parity 矛盾（D-74）。
- legacy 复审 medium/low：refused sessionList 状态为 completed；无引用但 `observed_spans>0` 的可见 turn 导出丢为 0（D-75）。
- runtime 复审：R4 修复成立；residual：delete 与 list/read 竞态可致 500 或 clear 中断；`CorruptSessionError` 被 409 误标为暂态。
- S8 gate re-audit：freshness/artifacts/commands PASS；发现 round 4 文案滞后。
- 修复：D-74/D-75；`jsonl.list` 跳过已消失文件；`book_sessions`/`clear_pending_asks` 跳过删除竞态；`CorruptSessionError`→500；新增 6 个回归测试；926 passed/4 skipped；parity 98/98；shadow passed；browser-ws 32 帧/12 引用。

### Round 6（2026-12-12，修复记录）

- 6A/6B 复审：C5 导出 snapshot 只剩 text/reasoning；C10 证据无 commit/command 且 STATE.last_commit 落后；F4 journal 未处理 `SessionNotFoundError`（500）；F5 meta 无 pending_ask 时由 turn.ask 反推；F6 journal 把 legacy failed 改成 error；C3 history tool 角色；C9 `prompt_tokens` 误报；parity 行膨胀（98 行/96 唯一/2 副本/5 metadata-only）。
- 修复：D-76 快照整记录回写；D-77 tool 角色只存 `legacy/history`+导出；D-78 无 meta pending_ask 时以 `ask/resolved(legacy-meta-empty)` 清空；D-79 journal 状态取 legacyStatus 原词表；D-80 自动 C9 扫描；D-81 native/imported 回滚演练口径；D-82 parity 行标注。新增 journal 404/500 路由映射、failed journal 状态、tool history、F5、C5 断言等回归测试。
- 证据：`V1-10b-concurrency.json`（Round 6 时 11/11；Round 7 重写为 6 屏障探针 + 13 pytest，13/13）、`V1-10b-rollback.json` 4/4（native+imported 导出回滚、旧路由/env 扫描 0）、`V1-10b-mutations.json` M1-M8 8/8 killed、`V1-10b-evidence-scan.json` 0 命中、parity 98/98（96 唯一）、936 passed/4 skipped；shadow/browser-ws 在最终 commit 重新生成。
- 待办：A/B/C 独立复验 zero_blocking 后进入 S9。

### Round 7（2026-12-12，最终 A/B/C 复验与修复）

- Round A（规格盲测）：98 会话 parity 98/98；冻结探针 `probe_c1` 读 `data.kind` 而 `turn/end` 载荷是 `data.reason.kind`，产生假 blocker；C6/C9/C10 在盲测协议下无法取证。
- Round B（实现对抗）：M1–M8 全部 killed；C10 浏览器证据陈旧且脏树（待最终重生成）；发现 journal 按冻结 header 指纹过滤，换语料后新 turn 消失、旧 turn 反显（blocking，D-86）。
- 修复：D-86 逐 turn 指纹 + 原始 meta 回退（3 个回归测试）；D-88 探针修正并重冻 v2（7/7 exit 0）；C6 增补 clear-vs-import 屏障探针（6 探针 + 13 pytest）；C10 全部执行 artifact 在代码 commit `dc63ba3` 的干净树重生成。
- 最终证据：parity 98/98、conformance 4/4、concurrency 6/6 + 13/13、rollback 4/4、mutations 8/8、evidence-scan 11 文件 0 命中、shadow passed、browser-ws passed（26 帧）、内置浏览器 gate passed（提交/引用 2 处/刷新恢复/双标签一致/停止→cancelled「（已停止）」）；945 passed/4 skipped。
- Round C（证据审计）：C1–C9 PASS；C10 仅剩 trace 无内嵌 provenance 与 evidence.json 元数据陈旧 → 已补 trace sidecar（sha256/帧数/字节/命令/commit）并在最终 docs 树刷新 evidence.json；Round C2 复核后写 gate/ledger。
