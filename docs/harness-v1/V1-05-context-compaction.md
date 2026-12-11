# V1-05 · Context + Compaction（S2 设计）

> 范围来源：`docs/开发404.md` §2.6。依赖：V1-01 session、V1-02a LLM、V1-03 tools、V1-04 agent loop。
> DSH pin：`da0d9842537f4ce472691d53ad9467eaa5a0b0a8`。证据：`V1-05-evidence.json`（77 条，`source_verified=true`，2 条组合区间已注明 drift）。
> 状态：S2 设计稿（2026-12-11），S3 由 2026-12-11 用户授权覆盖（不改变已裁决范围）。

## 1. 范围裁决（S0）

本 V1 必须交付：

1. **Prompt sections**：命名、order、scope 覆盖、complete、waterfall、变量严格插值、retire/replacement、tool schema canonical order；
2. **Admission**：`system/message` 增量 admission（sections/contentIndex/state/reset/complete），`compaction/summary` 后 `needsRebuild` 与 reset rebuild；
3. **Runtime context**：`PromptContext` → durable user snapshot（runtime-context source），每次 assembly 只在变化时写；step 内 refreshContext 只刷新 contexts；
4. **Token meter**：固定 4 chars/token 估价、provider usage anchor + signed surface delta、shadow price fold、projectedTokens/contextPressure；
5. **Compaction 事务**：`compaction/start` durable 锁（orphan/end-seed 检测）、`compaction/summary`、`compaction/end`（失败只 close 一次）、`compact-checkpoint` source 的 surface replace、shadow price、summary 严格小于被替换 span、whole-surface / selected-span stability；
6. **三条触发路径**：pre-step pressure、模型切换前用旧 route 压缩（失败 fail-closed）、`CONTEXT_WINDOW_EXCEEDED` overflow retry（surface generation 前进才 retry）；
7. **Range selection**：保留最近尾部、system head 保护、tool call/result 两端 balanced；
8. **Tool-result pruner**：model-free head/tail 保留 + `compaction/prune` shadow price + 同 seq replace；
9. **Context seam**：runtime-context snapshot + pre-step context message seam；三类外部 context 插件（agent-instructions/time-context/session-reference）只留 seam（D-26）；
10. **引用可追溯**：domain 引用消息是带自有 `source.kind` 的 durable user message；surface 压缩可以 shadow 它，但 append-only log + `shadowedSeqs` 保留原文，retained 尾部或 V1-10a 的重新注入使其与摘要共存（D-25）；
11. **接线**：loop 默认 assembler 切换为本 V1 的 SystemPromptAssembler；一个非测试消费者跑通“长会话触发压缩后继续回答”。

**明确不做**：Cordis waterfall 插件链/多 scope 继承树（只做 global + 单 scope 名覆盖）；SQLite/跨进程；domain 引用校验（V1-10a）；前端投影（V1-06）。

**退出标准**：长会话超预算仍能继续；压缩后引用可追溯；不出现 tool result 找不到 tool call；有并发压缩竞争测试；有反例证明“摘要不比原 span 小”会被拒绝。

## 2. Evidence 摘要与 drift

- sections/admission：`system-prompt/src/index.ts:84-100/191-203/305-308/661-680/696-715/799-815/835-861`；`admission.ts:102-194`；`projection.ts:41-63`。
- context：`runtime-context.ts:12-92`；`surface.ts:136-143`；`agent.ts:286-311/442-459`。
- meter：`token-meter/src/estimate.ts:12-53/95-104`；`index.ts:162-195`；`projection.ts:22-31`；`usage-projection.ts:186-200`；预算 `compaction-basic/src/config.ts:172-204`。
- compaction：`compaction/src/types.ts:17-120`、`checkpoint.ts:20-41`、`tool-pairing.ts:29-125`；`compaction-basic/src/region.ts:118-515`；`index.ts:124-283/329-400/418-489`；`summarizer.ts:51-198`；pruner `index.ts:83-181`、`config.ts:7-63`。
- 触发：pre-step/model-switch/overflow 见 `compaction-basic/src/index.ts:191-283`；`agent.ts:525-543` 的 request-error→retry。
- drift：wiki 07 的预算公式跨 172-204 两段（已拆两条）；compactIfNeeded 分 240-255/279-283（已合并并复核）；wiki 08 未给 `surface.replaceGeneration` 锚点（直接引 `surface.ts:258`）；request-error 未在 wiki 05 展开（直接引 `agent.ts:525-543`）。

## 3. 模块布局

```text
src/bookfriend/harness/context/
  __init__.py
  system_prompt.py   # PromptSection/PromptContext 注册表、assemble、render、variables、tool order
  admission.py       # system/message admission diff / replace / rebuild
  runtime.py         # RuntimeContextProjection + refresh_context
src/bookfriend/harness/meter/
  __init__.py
  estimate.py        # 固定估价（blocks/messages/tools）
  meter.py           # TokenMeter.measure/estimate_message/projected/context_pressure
  surface_fold.py    # surface 价格 fold + shadow price 事件
src/bookfriend/harness/compaction/
  __init__.py
  types.py           # CompactSpec/CompactionResult/错误
  pairing.py         # tool pairing balance
  region.py          # range selection/validation + 事务
  summarizer.py      # prompt framing + LLM summarize
  pruner.py          # model-free tool result prune
  engine.py          # BasicCompactionEngine（三条触发）
```

依赖方向：`compaction → context/meter/session/llm`；`context → session/llm`；`meter → session/llm`；agent 只依赖 context/meter/compaction 的抽象接口，不反向 import。

## 4. Durable 词汇（新增）

```json
// compaction/start（log-only）
{"compactionId":"...","sourceCommandId":"...?","turn":3|null}
// compaction/summary（log-only；后接 user/message replace）
{"compactionId":"...","sourceCommandId":"...?","summary":[{"type":"text","text":"..."}],
 "shadowedRange":{"start":12,"end":9},"shadowedSeqs":[12,15,9],
 "shadowedTokenCount":1234,"provider":"...","model":"...","maxTokens":2048?,
 "usage":{"inputTokens":..,"outputTokens":..}?,"rawOutput":[...]?,"llmStreamCall":true?}
// compaction/end（log-only）
{"compactionId":"...","sourceCommandId":"...?","turn":3|null,"error":"...?"}
// compaction/prune（log-only；后接 tool/result replace）
{"shadowedRange":{"start":7,"end":7},"shadowedSeqs":[7],"shadowedTokenCount":456}
```

`user/message` 新增 source kinds（全部 durable）：
- `system-prompt`：`{"kind":"system-prompt","sections":[{"name","state":"active|retired","contentIndex","order"?}],"reset"?,"complete"?}`；
- `runtime-context`：`{"kind":"runtime-context","form":"snapshot","sections":[{"name","text"}]}`；
- `compact-checkpoint`：`{"kind":"compact-checkpoint","compactionId","sourceCommandId"?}`；
- 其它 context：`{"kind":"<name>","form":"snapshot|recall","sections":[...]?}`（seam，D-26）。

`surface` 新增 `replace_generation` 计数（每次 replace +1），用于 overflow retry 与 request/header `reason="series"`（关闭 D-24）。

## 5. System prompt 设计

### 5.1 注册与 scope

```python
@dataclass(frozen=True)
class PromptSection:
    name: str; text: str; order: int = 0
    complete: bool = False
    replacement: str | None = None     # 覆盖默认 supersession notice
    retire: bool = False
    interpolate: bool = True
@dataclass(frozen=True)
class PromptContext:
    name: str; order: int; text: str | Callable[[AssembleContext], str]
    required: bool = False; interpolate: bool = True
```

`SystemPrompt` 持有 global layer 与 named scope layer（同一 name 后注册覆盖；scope 链只有一层）。`section()/context()/tools()` 返回 dispose。注册时校验 name 非空、order int、complete 不重复生效、变量名格式。

### 5.2 assemble

1. 抓取 committed admission state 与 retained sources；
2. 合并 global→scope：同名 section 取最近 scope 的最新注册；complete 标记收集；
3. 求值 sections（retire 排除），严格插值 `{{name}}`（未注册/undefined/格式错抛错）；
4. tool providers：`toolStep` 优先，否则 registry；深拷贝 parameters；knownNames 合并；`toolOrder` 校验后排序（未列出按 `<unlisted-tools>` 或字典序）；
5. contexts：按 order 求值，非空保留 name+text；
6. waterfall seam：`assemble_listeners(assembly, ctx)` 顺序调用；之后 sections 重排；complete 存在时强制唯一；runtime suppress 时只留 required context；
7. 返回 `PromptAssembly(sections, contexts, variables, tools, complete, system_updates)`；无 session 时 system_updates 为空。

### 5.3 render 与 admission

- `render_prompt(assembly)`：过滤 retire、插值、trim、去空、`\n\n` 连接；
- `AdmissionState(sections: dict[name,{text,order}], complete: bool, needs_rebuild: bool)` 由 `system/message` source.sections 折叠；`compaction/summary` 置 needsRebuild；无 source.sections 或 reset 规则按证据实现；
- `assemble_system_admission(state, sections)`：needsRebuild→rebuild；complete 变化→replace；否则 delta（新增/文本或顺序变化/retired）；无变化返回空；
- delta 生成一条 system message，变化 section 带默认 replacement notice；retirement 单独 notice；source.sections 记录 contentIndex；
- rebuild：不为旧 additions 写 notice；先对旧非空 additions 写空 replacement（清节点），最后写 head reset（append 或 replace system head）；失败时保留 needsRebuild；
- loop `_admit_system` 改为：每次 attempt 调 `assembly.system_updates(retry=not first_attempt)`；首 commitment 即使空也写空 system head；retry 只允许 rebuild。

## 6. Runtime context 设计

- `RuntimeContextProjection(session)`：初始化从最新 `runtime-context` surface 节点恢复 retained(seq,sections)；监听新事件：runtime-context append 更新；任何 replacement 的 sourceEventSeqs 包含 retained.seq 则清空；
- `project(sections)`：首次/替换 intro 不同；sections 不变返回 None；空 sections 写 CLEARED；转义 `</system-reminder>`；
- loop pre-step：assembler 产出 assembly 后，默认 waterfall 把 `project(render_context_sections(assembly))` 追加到 claimed 之后；它作为普通 user message 进入 step；
- step：每 attempt `refresh_context(assembly, ctx)` 只更新 contexts；首次 attempt 写 claimed（runtime-context 占位替换为刷新后的 snapshot），后续 attempt 不重写 claimed，只写 systemUpdates（retry 仅 rebuild）。

## 7. Token meter 设计

- `estimate_text(text) = ceil(len(text)/4)`；block overhead 4；role overhead 4；tool-call 分别计 name/arguments；tool schema `ceil(len(json)/4)+4`；system 按 text 计；message 空 system 计 0；
- `SurfacePrice`：对每个 surface node 计算 heuristic/route 价格；`compaction/summary`、`compaction/prune` 提供被 shadow 的 heuristic 价格，replacement 价格由普通估价得到；fold 维护 `surface_tokens` 与 nodes；replace 的 delta = replacement - shadowed；
- `measure(session, header=None)`：
  - fold 到 durable tail；anchor = 最新 `assistant/message` 的 usage + 其后 `request/header`；
  - header 是当前 canonical（可传 proposed）；anchor header 相等才用 anchor；
  - baseline = usage（若 usage >= estimateTools+anchorSurface）否则 estimated；
  - `surface_delta = current_surface - anchor_surface`（可负）；`total = max(0, baseline + delta)`；
  - 返回 `TokenMeasurement(baseline, surface_delta, total, surface_tokens, nodes)`；nodes 带 seq/heuristic/route；
- `estimate_message(message)` 供 shrink 比较与 pruner shadow price；
- `projected_tokens/pressure` 作为展示值，不参与 gating；compaction 只用 `measure().total_tokens`。

## 8. Compaction 设计

### 8.1 类型与错误

```python
@dataclass(frozen=True)
class CompactSpec:
    context_window: int; reserved_completion: int; headroom: int
    threshold_ratio: float = 0.8; retain_ratio: float = 0.16
    retain_tokens: int | None = None
    compaction_retries: int = 1; max_overflow_retries: int = 1
    # 派生：message_budget/pressure_budget/threshold/retain；retain<threshold 否则 TargetPressureConfigError
@dataclass(frozen=True)
class CompactionResult:
    compaction_id; start_seq; summary_seq; end_seq; summary: tuple[dict,...]
    shadowed_range: tuple[int,int]; shadowed_seqs: tuple[int,...]; shadowed_token_count: int
class ManualCompactionError(Exception): code in busy|cancelled|changed|summary|commit|persistence
```

### 8.2 Pairing / range

- `event_delta(event)`：assistant/message 的 tool-call 数 +N；tool/result -1；其它 0；
- `balance_cache(session)`：按当前 surface 顺序 fold；任何时刻 <0 → corrupt；缓存以 `replace_generation` 失效；
- `balanced_before(seq)/after(seq)`：取对应 cut；seq 不在 surface 抛错；
- `select_range(session, measurement, retain_tokens)`：
  1. measurement.nodes 与 surface 完全一致，否则抛错；
  2. first_idx = 1 若首个是 system head，否则 0；
  3. 从尾部累计 route tokens 到 retain；向前退到 balanced_before；
  4. 若退到 first_idx 或更前 → None；
  5. 返回 `(surface[first_idx], surface[keep_idx-1])`；
- `validate_region(session, start, end)`：两端在 surface、start 位置 ≤ end、不含 system head、before(start) 与 after(end) balanced；返回 shadowed_seqs/indices。

### 8.3 事务

`compact_region(session, start, end, summarize, *, owner: int|None, stability, flush=None, signal)`

1. `owner is None` 时先检查 signal；validate_region；
2. `inspect_entry_state`：open_turn（最新未闭合 turn）、unmatched compaction/start、latest session/end-seed；unmatched start 且无更新 end-seed → busy；
3. manual（owner None）要求无 open turn；auto 要求 open turn 且 turn 编号匹配；
4. 生成 compactionId；**同步** append `compaction/start{compactionId,turn:owner}`（durable lock）；
5. `prepare`：重新 measure；selected nodes 必须等于 shadowed_seqs；`shadowedTokenCount=sum(heuristic)`；`shadowedRouteTokenCount=sum(route)`；input = system head + selected 的 derive messages + 最新 header tools；
6. `summarize(input)`：失败时若未取消，重跑 stability；调用 `summary_error_recover` seam，true 才重新 prepare 重试，否则抛原错；
7. frame summary 为 checkpoint message；`estimate_message(framed) >= shadowedRouteTokenCount` → 抛“summary is not smaller”，不提交；
8. 再次 assertStable；append `compaction/summary`（含 shadowed range/seqs/count/provider/model/maxTokens/usage/rawOutput/llmStreamCall）；
9. append `user/message` checkpoint：`surfaceOp=replace(start,end)`、`sourceEventSeqs=[startSeq,summarySeq,...shadowed]`、source=compact-checkpoint；
10. append `compaction/end`；成功后 manual 若 flush 失败 → persistence（不回滚）；
11. 任一步失败：若尚未 close，尝试一次 append `compaction/end{error}`；close 也失败则保留 unmatched start；manual 按 8.1 分类，auto 抛原错。

`stability=whole-surface`：re-measure 的 nodes 与 prepared 深度相等；`selected-span`：重新 validate 且 shadowed_seqs/measurement 不变，span 外新增不影响。

### 8.4 summarizer

- `frame_summary(summary)`：preamble + `<compacted-summary>` + blocks + close；只接受 text block，image → UNSUPPORTED_CONTENT；
- `summarize_with_llm(llm, target, input, max_tokens, signal)`：messages = input.messages + instruction（最后 user）；tools=header tools；purpose="compaction"；消费流用 BlockAssembler；finish：error/aborted→LlmError，max-tokens→MAX_TOKENS 错误；无 text→错误；
- route 选择：显式 summarization provider/model → 最新 assistant/message.source → 最新 request/header → agent options。

### 8.5 Pruner

- `prune_content(blocks)`：按 code point 总长；≤ threshold 返回 None；否则保留 head/tail，中间插 marker；非 text 原样；
- `prune_session(session, meter)`：snapshot 当前 surface tool/result；对每个超预算：derive message → prune → append `compaction/prune`（shadow price=estimate_message(original)）→ append 新 tool/result（保留 data/source/callId，`surfaceOp=replace(seq,seq)`，`sourceEventSeqs=[seq]`）；
- 默认 threshold 8192/head 4096/tail 1024；校验 head+marker+tail≤threshold。

### 8.6 Engine 与触发

`BasicCompactionEngine(llm, meter, pruner, configs)`：

- `compact_if_needed(session, agent_target, trigger, signal)`：
  - pressure：measure（可传 proposed header）；达 threshold 先 prune 再 measure；仍达 threshold → 选 range → compact_region(owner=current turn, stability=whole-surface)；循环 compaction_retries；无 range 时 requireBelowThreshold 决定抛错或 None；
  - context-overflow：先 prune；再按 retain_tokens=0 选 range；若 replace_generation 前进则返回 retry；
- `compact_now(session, signal)`：必须在 idle maintenance 中；无 range 返回 None 且不写事件；owner=None/stability=selected-span/flush；错误包装 ManualCompactionError；
- 自动触发（在 AgentLoop 中）：
  - pre-step：若 proposed route 与最新 header 不同 → 用**旧 header** 做 pressure（requireBelowThreshold=True），失败抛 `MODEL_SWITCH_COMPACTION_FAILED`；否则普通 pressure，失败只 warn 继续；
  - request-error：当 failure.code == CONTEXT_WINDOW_EXCEEDED 且未超 maxOverflowRetries → compact_if_needed('context-overflow')；若 surface replace_generation 前进则 retry 同一 attempt（重新 build request），否则保留原错误；assistant/message 成功后重置 overflow 计数。

### 8.7 Loop 集成

- `AgentLoop` 新参数/依赖：`system_prompt`, `token_meter`, `compaction`（Protocol，可为 None）；默认无 compaction 时行为与 V1-04 一致；
- `prompt_assembler` 保留 Protocol；V1-05 提供 `SystemPromptAssembler`（adapter over SystemPrompt）；
- `_pre_step`：assembler → runtime context project → pre-step hook → 返回 `PreparedStep(messages, assembly, tool_step, selection)`；hook 可改 messages；
- `_step`：`assembly.system_updates(retry=not first_attempt)` 写 system/message；首次 attempt 写 claimed（runtime-context 占位由刷新后的 context 替换）；刷新 context 在每次 attempt；
- `_log_request`：header 变化或 `startsSeries`（surface.replace_generation 前进）→ reason `series`/`change`；关闭 D-24；
- `request-error`：`_step` 在 failure outcome 后调用 loop 的 `request_error_hook(failure, turn, step, token)`；返回 retry → 重新 attempt（同一 step，first_attempt=False）；否则按原逻辑继续 retry/fallback 或抛错；
- `run_maintenance` 已存在；`Agent.compact_now()` 委托 engine 在 maintenance 中执行。

## 9. 验收标准

1. 长会话超预算仍能继续：pressure 触发 prune/summary 后 turn 继续；
2. 压缩后引用可追溯：retained 尾部 citation 与摘要共存；被 shadow 的 citation 在 log 与 `shadowedSeqs` 可查；
3. 不出现 tool result 找不到 tool call：range 两端 balanced；pruner 保留 callId/source；
4. 有并发压缩竞争测试：两个 compact 并发只有一个获得 lock；unmatched start 视为 busy；
5. 反例：“摘要不比原 span 小”被拒绝；unbalanced range 被拒绝；surface 在 summary 期间变化被拒绝；close 失败保留 orphan；
6. 触发路径：pre-step pressure、模型切换 fail-closed、overflow retry（generation 前进才 retry）；
7. system admission：首 commitment 空 head、delta notice、complete 替换、compaction rebuild；
8. runtime context 只在变化时写；step 内 refresh 不重写 sections；
9. meter：usage anchor + signed delta；shadow price 使压缩后 total 下降；
10. 接线：一个非测试消费者跑通压缩后继续回答。

## 10. Conformance seed（C06）

| 场景 | DSH 锚点 | 测试 |
|---|---|---|
| sections order/complete/waterfall | system-prompt/index.ts:696-815 | `test_context_assembly.py` |
| admission delta/replacement/rebuild | admission.ts:102-194；projection.ts:41-63 | `test_context_admission.py` |
| runtime context snapshot/refresh | runtime-context.ts:46-92；agent.ts:442-459 | `test_context_runtime.py` |
| token anchor + shadow delta | token-meter/index.ts:162-195 | `test_meter.py` |
| range/pairing | region.ts:118-155；tool-pairing.ts:29-125 | `test_compaction_region.py` |
| 事务锁/summary/end/stability | region.ts:183-276/402-474 | `test_compaction_transaction.py` |
| shrink 反例 | region.ts:416-428 | `test_compaction_counterexamples.py` |
| overflow retry | compaction-basic/index.ts:240-283；agent.ts:525-543 | `test_compaction_triggers.py` |
| pruner | pruner/index.ts:83-181 | `test_compaction_pruner.py` |
| 非小说 smoke（长会话） | CONFORMANCE-SEEDS C06 | `test_harness_v1_05_nonfiction.py` |

## 11. 测试计划

- 单元：section registry/order/complete/variables/tool order；admission diff/notice/reset；runtime retained/generation；estimate/measure/anchor/delta；pairing/range/validate；pruner。
- 集成：agent loop + system prompt + runtime context；pressure 触发压缩后继续；模型切换失败；overflow retry；manual compact_now。
- 反例：unbalanced range；system head 保护；summary 不小于 span；surface change；double compaction busy；close 失败 orphan；image summary；max-tokens summary；orphan tool result（corrupt surface）。
- 并发：两线程同时 compact；与 steer/inbox append 并发。
- 回归：`pytest tests -q`、`ruff`、断言审计、evidence audit。
- 真实 smoke：`RUN_LIVE_LLM=1` 才跑；默认 skip。

## 12. Integration seams

- 暴露：`SystemPrompt`/`SystemPromptAssembler`、`RuntimeContextProjection`、`TokenMeter`、`CompactionEngine`/`BasicCompactionEngine`、`ToolResultPruner`、`Agent.compact_now`；
- 消费：V1-04 loop（assembler/hooks）、V1-06 projections/API（meter pressure、compaction events）、V1-08/09（maintenance 与 jobs）、V1-10a（citation source + context 注入）、V1-10b（cutover）。
- V1-06 将从 `compaction/*`、meter、system admission 生成投影；本 V1 不定义 UI。

## 13. 风险与回滚

- 全局默认 assembler 改变：保留 `StaticSystemPrompt` 与 `prompt_assembler` 参数；未配置 SystemPrompt 时行为不变。
- 事务非原子（summary LLM 异步）：lock + stability + 一次 close 保证可恢复；崩溃留 orphan start 可检测。
- token 估价偏差：只用固定启发式；不声称精确 tokenizer；provided contextWindow 来自 adapter resolve。
- CJK/emoji：Python len 按 code point，DSH 按 UTF-16 code unit；差异登记 D-27（BMP 中文相同，补充平面字符有偏）。
- 回滚：context/meter/compaction 都是新模块；loop 集成可用开关/注入 None 回到 V1-04 行为。

## 14. Wiki 反哺项

- 07 §3 的 admission `source.sections` 形状已由本 V1 补证；08 §5.4 的 `shadowedRange` 非数值区间需在 wiki 强调；
- 07 未写 `refreshContext` 与 `systemUpdates(retry)` 的关系；本 V1 文档已记录，反哺时补；
- 08 未给 `replaceGeneration` 锚点；反哺补 `surface.ts:258`；
- 08 的 `compaction/summary`/`prune` adjacency 是契约；反哺时标红。

## 15. 决策与承接

- D-24 在 V1-05 关闭：`request/header{reason:"series"}` 用 `replace_generation` 前进触发；
- D-25 引用可追溯：citation 作为带 source.kind 的 durable user message；surface 可 shadow，log + shadowedSeqs 保留；retained 或 V1-10a 重注入与摘要共存；
- D-26 context 插件 seam：V1-05 只实现 runtime-context 与 pre-step 注入 seam；agent-instructions/time-context/session-reference 不实现，owner V1-10a；
- D-27 token 估价 code point vs UTF-16：Python len；影响仅补充平面字符。

## 16. 审查记录

| round | reviewer | findings | verdict |
|---|---|---|---|
| 1 | independent-subagent | B1-B5 blocking（system 顺序、尾部 append、pair 切分拒绝、admission 不收敛、end-seed 不清锁）+ N1-N14 | blocking_open |
| 2 | independent-subagent | B1-B5 fixed_verified；新增 N1 blocking：splice 后 meter fold 顺序与 surface 不一致 | blocking_open |
| 3 | independent-subagent | N1 fixed_verified；新增 R3-B1/B2 blocking：shadowedRange/SurfaceOp 仍按数值区间 | blocking_open |
| 4 | independent-subagent | R3-B1/B2 fixed_verified；全文 zero_blocking；R4 非阻塞项 N3/N4 随后修复，N1/N2 记录为文档化偏差 | zero_blocking |

审查账本：`V1-05-review-ledger.json`（四轮、commit 可追溯）。

## 17. 实现偏差与承接（S10）

- **位置语义（D-28）**：surface replace 按当前位置 span 落位（原位 splice），`startSeq/endSeq` 数值允许倒置；`shadowedSeqs` 是显式列表，`shadowedRange` 不做数值包含校验。meter fold 与 `Session.compact` 同步位置化。
- **admission 采用 full-snapshot**：每次 admission 写入完整 active section 快照并原位替换 system head；未实现 §5.3 的 per-section replacement/retirement notice 与 `assemble_listeners` waterfall（R3-N5/R1-N8）。行为收敛、可重建，notice 形式后置。
- **runtime context**：投影在消息真正 append 后才 commit（取消安全）；step 内重试不重写 claimed 的 snapshot。
- **summarizer**：输入包含 system head + selected messages，`signal` 透传；`SummaryInput.tools` 目前只有 header 名字，未随 GenerateOptions 下发（R4-N2，header 只存名字，schema 透传待 V1-10a 领域工具接线时补）。
- **自动压缩错误包装**：`compact_region` 对 auto/manual 统一包装为 `ManualCompactionError`（R4-N1）；loop 仍 fail-closed，turn/end 保留 `MODEL_SWITCH_COMPACTION_FAILED`。
- **D-24 关闭**：`request/header{reason:"series"}` 已由 `surface_generation` 前进触发并有回归测试。

