# 删除清单（DELETE-LIST）

> `docs/开发404.md` 的强制产物。ADR-003/008：迁移以删除为完成标准，每阶段有删除清单，双写有截止日。
>
> 规则：
> - 每项写清"删什么、为什么、哪个 V1 删、截止步骤"。
> - 延后必须先在 `DECISIONS.md` 新增条目（owner + 日期），否则视为未完成。
> - 未到删除步骤前，新功能不得继续往这些文件/分支里加（`CODING_PREFERENCES.md:218`）。

| V1 | 删除对象 | 代码证据 | 为什么必须删 | 截止步骤 |
|---|---|---|---|---|
| V1-04 | 旧 `for step in range(1, max_steps+1)` 的硬步数语义 | `src/bookfriend/agent.py:278/951` | DSH 无 step 硬上限；改为 token/时间预算 | V1-04 S9 |
| V1-06 | `_sse()` 手工帧拼接 | `src/bookfriend/server.py:1250-1260` | 改为 WebSocket mux 帧协议，不再手工拼 SSE | V1-06 S9 |
| V1-06 | `_last_event_id()` 与 SSE 续流/resume 端点 | `src/bookfriend/server.py:500-507/2200-2256/2296-2317` | D-04 已选 B：由 mux 的 generation + seq repair 取代 `Last-Event-ID` 续传 | V1-06 S9 |
| V1-06 | `get_session` 手工组装 messages/turns/active_turn/pending_ask | `src/bookfriend/server.py:1874-1909` | 改为 projection 读模型 | V1-06 S9 |
| V1-06 | `_done_payload` / `_stored_done_payload` / `_active_turn_payload` | `src/bookfriend/server.py:2109-2153/432-464` | 同上 | V1-06 S9 |
| V1-07 | `api.ts` 手写 `StreamEvent` / `readEventStream` / `parseBlock` | `web-next/src/lib/api.ts:310-320/338-378/423-452` | 前端只读 projection，transport 独立 | V1-07 S9 |
| V1-07 | `BookPage.tsx` 的 effect 同步 transcript 到本地 messages | `web-next/src/features/chat/BookPage.tsx:243-306` | 消除同一状态的第四份副本 | V1-07 S9 |
| V1-08 | 同步 `_run_research()`（子 Agent 临时对象） | `src/bookfriend/agent.py:2031-2095` | 换成 child Session + activation + notice | 已完成（2026-12-12，ProductionHarness research/D-31） |
| V1-09 | `_jobs` dict / `_submit_job` / `_prune_jobs_locked` / `knowledge_job` 轮询 | `src/bookfriend/server.py:193-195/624-666/608-621/1810-1817` | 禁止临时 dict + thread 冒充 registry | 已完成（V1-11b：`KnowledgeJobs` + `JobRegistry` scope，232842a） |
| V1-10a | `BookTools.execute()` if/else 分支 | `src/bookfriend/domains/novel/pack.py`（已迁移） | 工具经 registry 注册 | 完成（V1-10a S9） |
| V1-10b | 旧 `TurnRuntime` | `src/bookfriend/turns.py`（已删） | V1-04 退出标准"不依赖旧 TurnRuntime" | 已完成（2026-12-12） |
| V1-10b | 旧 turn 级 `SessionStore` / `SessionMeta` | `src/bookfriend/session.py`、`sessions.py`（已删） | 事件内核成为唯一事实源 | 已完成（2026-12-12） |
| V1-10b | 旧 `novel_harness.llm` 客户端（含 circuit breaker） | `src/novel_harness/llm.py`（已删） | harness runtime 成为唯一 LLM 路径 | 已完成（2026-12-12） |
| V1-10b | 旧 `useTurnStream.ts` 本地 transcript 状态 | `web-next/src/features/chat/useTurnStream.ts`（已删） | 由 projection store 取代 | 已完成（2026-12-12） |
| V1-10b | 旧 endpoint 的兼容层 | `server.py` 聊天/会话路由（已删） | 保留最多一个版本，到期删除；延后须登记 DECISIONS | 已完成（2026-12-12；journal 保留） |
| V1-11 | `src/bookfriend/agent.py`（knowledge 探针专用）与 `scripts/v1_10b_shadow.py` | `src/bookfriend/agent.py`、`scripts/v1_10b_shadow.py`（已删） | 探针迁 harness `HarnessProbeRunner`；一次性影子脚本不可再 import 已删模块 | 已完成（V1-11b，232842a） |

## 双写截止日

- 数据影子写（旧 JSONL + 新 event log）从 V1-10b S1 开始，至 V1-10b S9 关闭；`migration/shadow-diff.md` 必须逐项关闭，否则 G6 NO-GO。
- 旧 endpoint 兼容层最多保留一个 V1 周期；截止 V1-10b S10。
- 任何未按期删除的项，必须在 `DECISIONS.md` 新增条目写明 owner、日期、承接 V1，否则不得判该 V1 完成。

## 已完成 V1 的删除状态

- V1-01~03：无删除项（它们只新增 harness 模块，未接生产；旧栈仍在，由后续 V1 承接）。
- V1-04：harness AgentLoop 的 `max_steps` 硬上限已删除（D-05）；旧 `agent.py` 的 `max_steps` 参数已随 V1-11b 删除 `agent.py` 一并移除（D-57 关闭）。
- V1-06：生产 SSE/mux 删除项已在 V1-10b S4 完成（旧聊天 SSE/续流端点与 `_sse` helper 删除；harness 内部 `parse_event_stream` 保留）。
- V1-07：`api.ts` 手写 SSE 解析与 `BookPage` transcript effect 已在 V1-10b S4 删除；前端改用 projection store/mux。
- V1-08a：生产 `_run_research()` 已在 V1-10b S4 替换为 `ProductionHarness` 的 research 工具（child Session + activation wait）；控制面保持 V1-08b 实现。
- ~~V1-11：`web-next/e2e/{mobile,reader,stream-states}.spec.ts` 仍针对已删除的旧 `/api/sessions/*` 与旧 BookPage，按 D-73 由 V1-11 重写为 harness E2E 并删除旧 spec；V1-10b 不运行 `npm run test:e2e`。~~ **已关闭（V1-11a：17/17 harness E2E，证据 `V1-11a-e2e.json`/`V1-11a-conformance.json`）**
