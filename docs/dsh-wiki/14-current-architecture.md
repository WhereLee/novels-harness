# 14 · 当前项目架构考古

> 本页只描述当前仓库的事实，不评价 DSH。所有结论都引用本仓库源码；对 DSH 的对照放在 `15-current-gap.md`。
> 目标：回答“我们现在的 harness 实际是什么形状、状态归谁、为什么继续加功能会变成补丁”。

## 1. 结论摘要

| # | 结论 | 证据 |
|---|---|---|
| CUR-01 | 当前运行时是“FastAPI 单体 + 模块级全局状态”，不是独立的 agent runtime | `src/bookfriend/server.py:173-203` |
| CUR-02 | 一个 turn 的生命周期由 `TurnRuntime` 的内存事件日志驱动，SSE 只是它的读取端 | `src/bookfriend/turns.py:16-123` |
| CUR-03 | 会话持久化是 turn 级 JSONL；`turn_start`/`turn_snapshot` 是恢复锚点，不是 step 级事件日志 | `src/bookfriend/session.py:79-135` |
| CUR-04 | 同一个会话的状态至少分散在 4 个地方：`SessionMeta` JSON、会话 JSONL、进程内 `TurnRuntime`、React 本地 state | `sessions.py:19-34`, `server.py:173-203`, `BookPage.tsx:243-306` |
| CUR-05 | Agent 是一个 120KB 的单类，`run_question` 一个方法承担 step loop、重试、质量检查、引文校验和工具分发 | `agent.py:450-466`, `agent.py:951-...` |
| CUR-06 | 工具分发已迁到 domain pack registry（V1-10a）：`BookTools.execute` 只做 registry 查询与旧错误契约适配，不再按工具名分支 | `src/bookfriend/tools.py:110-126`, `src/bookfriend/domains/novel/pack.py` |
| CUR-07 | LLM 是具体客户端类 + 内嵌 retry/circuit breaker，没有 adapter seam | `novel_harness/llm.py:383-434`, `987-1155` |
| CUR-08 | 前端把服务端 transcript 复制进本地 `messages`，再用 effect/ref 补 active turn、停止、重试、引用 | `BookPage.tsx:243-306`, `useTurnStream.ts:130-381` |
| CUR-09 | 后台任务只有知识库构建用的临时 dict/thread，不是统一 job registry | `server.py:608-647` |
| CUR-10 | 鉴权是 Java→Python 的 HMAC 中间件，不是用户/租户身份体系 | `internal_auth.py:98-184` |
| CUR-11 | 当前仍有值得保留的领域资产：turn 恢复、引用校验、book map、检索工具、阅读档案 | `agent.py`, `tools.py`, `book_map.py`, `evidence.py` |

## 2. 运行时拓扑

### 2.1 模块级全局状态

【实现事实】server 模块直接持有 turn runtime、活跃会话、活跃书、job 和 book cache。所有 HTTP handler 共享这些对象。

**Evidence** `src/bookfriend/server.py:173-203`

```python
_turn_runtime_lock = threading.Lock()
_turn_runtimes: OrderedDict[str, TurnRuntime] = OrderedDict()
_active_turn_by_session: dict[str, str] = {}
_send_lock = threading.Lock()
...
_active_sessions: set[str] = set()
_active_knowledge: set[str] = set()
_active_book_counts: dict[str, int] = {}
...
_jobs: dict[str, dict[str, Any]] = {}
```

【判断】这意味着进程就是运行时边界：重启即丢失 live turn；多进程部署需要重新设计所有全局状态的归属。当前没有 `SessionStore`/`AgentRegistry`/`JobRegistry` 这类可替换 seam。

### 2.2 一个 turn 如何运行

【实现事实】`send_message` 先做 session/turn 幂等检查，写 `turn_start`，创建 `TurnRuntime`，然后用后台线程运行 agent；HTTP 返回 SSE，SSE 只是 attach 到 runtime。

**Evidence** `src/bookfriend/server.py:2320-2396`

```python
with _send_lock:
    runtime = _get_turn(turn_id)
    ...
    _ensure_session_turn_state(record, meta, manager, store)
    if not _begin_session_work(session_id, record.id):
        raise HTTPException(status_code=409, detail="这个会话正在处理中")
    try:
        start_record = store.append_turn_start(...)
        ...
    runtime = TurnRuntime(turn_id, session_id, text)
    _remember_turn(runtime)
    _set_active_turn(session_id, turn_id)
    _start_turn_snapshotter(store, runtime)
```

【实现事实】`TurnRuntime` 是内存 append-only 事件日志，`publish` 写事件、终止事件关闭 runtime、`snapshot` 折叠出可见草稿。

**Evidence** `src/bookfriend/turns.py:16-60`

```python
class TurnRuntime:
    TERMINAL = frozenset({"done", "cancelled", "error"})
    ...
    def publish(self, kind: str, data: Any) -> int:
        with self._condition:
            if self._closed:
                return self._events[-1].seq if self._events else 0
            seq = len(self._events) + 1
            self._events.append(TurnEvent(seq, kind, data))
            if kind in self.TERMINAL:
                self._closed = True
                self.status = kind
                self.done_event.set()
```

【判断】这和 DSH 的 per-session event log 很像，但作用域是**一个 turn**，不是整个 session；事件也没有写入持久层，只有快照每 750ms 落盘。

### 2.3 会话持久化

【实现事实】SessionStore 的写入单位是 turn：最终 `type:"turn"` 记录包含 question/answer/trace/tool_trace/citations/process；`turn_start` 和 `turn_snapshot` 只是恢复锚点。

**Evidence** `src/bookfriend/session.py:47-77`

```python
record = {
    "ts": ...,
    "type": "turn",
    "turn_id": result.turn_id,
    "question": result.question,
    "answer": result.answer,
    "status": result.status,
    ...
    "tool_trace": result.tool_trace,
    "citations": result.citations,
    ...
    "trace": result.trace,
}
...
self._append_record(record)
```

【实现事实】`turn_snapshot` 只保存可见草稿、process、cursor、elapsed，不保存 step/assistant/tool call 事件。

**Evidence** `src/bookfriend/session.py:103-135`

```python
def append_turn_snapshot(
    self,
    turn_id: str,
    *,
    status: str,
    status_text: str,
    text: str,
    reasoning: str,
    process: list[dict[str, Any]],
    last_event_seq: int,
    elapsed_ms: int,
) -> dict[str, Any]:
```

【判断】当前日志足以“刷新后渲染草稿”，但不足以“回放每个 step、fork 会话、恢复 tool call 配对、做投影缓存”。这是和 DSH 最大的结构性差距之一。

## 3. Agent 与工具

### 3.1 单类 Agent

【实现事实】`BookFriendAgent` 是唯一的 agent 实现；`run_question` 一个方法从构造 tools、拼 prompt、step loop、超时、quote retry、质量重写一直到 finalize。

**Evidence** `src/bookfriend/agent.py:450-489`

```python
def run_question(
    self,
    question: str,
    history: list[dict[str, Any]] | None = None,
    state: dict[str, Any] | None = None,
    *,
    max_tool_calls: int | None = None,
    ...
    memory_anchors: dict[str, list[str]] | None = None,
) -> QuestionResult:
    started = time.monotonic()
    usage = Usage()
    ...
    tools = BookTools(
        self.book,
        web,
        usage,
        memory=self.memory,
        book_map=self.book_map,
        knowledge=self.knowledge,
        research_runner=...,
        profile_update=self.profile_update,
    )
```

【判断】这是 application service，不是可替换的 agent loop。任何新能力（子 Agent、job、inbox、compaction）都只能继续往这个方法里加分支。

### 3.2 工具分发（V1-10a 迁移后）

【实现事实】V1-10a 把 `BookTools.execute` 的 if/else 链迁到 domain pack 的 `ToolDefinition` registry（定义在 `src/bookfriend/domains/novel/pack.py`）；`execute` 只做 registry 查找、构造 `ToolRunContext` 并还原旧错误文本契约，不再按工具名分支；`BOOK_TOOL_SCHEMAS` 由 pack 规格派生。

**Evidence** `src/bookfriend/tools.py:110-126`

```python
    def execute(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        tool = self.tool_registry.get(name)
        if tool is None:
            return {"error": f"未知工具：{name}"}
        context = ToolRunContext(
            call_id="",
            tool_name=name,
            arguments=args,
            cancel=CancelToken(),
        )
        try:
            return tool.execute(args, context)
        except ToolInputError as exc:
            return {"error": str(exc)}
```

【判断】生产 `agent.py` 仍直接持有 `BookTools`，旧 turn 逻辑未换；但工具定义已是声明式对象并带 schema/policy/presentation 接缝，V1-10b cutover 可直接挂到 harness。

### 3.3 LLM 客户端

【实现事实】`ResponsesClient` 直接实现协议；`ResilientClient`/`FallbackClient` 在同一个文件里做 retry、circuit breaker、协议回退。

**Evidence** `src/novel_harness/llm.py:383-434`

```python
class ResponsesClient:
    """Stateless OpenAI Responses client with reasoning and tool streaming."""
    protocol = "responses"

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        ...
    ) -> LLMResponse:
```

【判断】没有 `LlmAdapter` 接口、没有 prepared call、没有 adapter 注册表；未来多 provider/多模型选择、usage 归一化、错误 taxonomy 都要继续加 if。

## 4. API 与前端状态

### 4.1 API 是手工组装读模型

【实现事实】`GET /api/sessions/{id}` 直接从 `SessionMeta` + `SessionStore.turns()` 拼出 messages/turns/active_turn/pending_ask；没有 projection registry。

**Evidence** `src/bookfriend/server.py:1874-1909`

```python
@app.get("/api/sessions/{session_id}")
def get_session(session_id: str) -> dict[str, Any]:
    ...
    return {
        "session": meta.to_dict(),
        "book": record.to_dict(),
        "messages": store.messages(...),
        "turns": [ {...} for turn in turns ],
        "active_turn": _active_turn_payload(record, meta, store),
        "pending_ask": meta.pending_ask,
    }
```

【判断】读模型和存储直接耦合；每加一个 UI 状态就要改 server payload 和前端类型。

### 4.2 前端复制 transcript

【实现事实】`BookPage` 把 `sessionQuery.data.turns` 转成 `messages` 存进本地 state；active turn 再 push 一条 user/assistant 消息；onSettled 再手动 append。

**Evidence** `web-next/src/features/chat/BookPage.tsx:243-306`

```tsx
useEffect(() => {
  if (!sessionQuery.data) return;
  const turns = sessionQuery.data.turns ?? [];
  const active = sessionQuery.data.active_turn;
  const base = turnsToMessages(turns);
  if (active) {
    base.push({ id: `u-active-${active.turn_id}`, role: "user", content: active.question });
    ...
  }
  setMessages(base);
  ...
  if (active && active.status === "running") {
    void attachTurnRef.current(sessionId, active.turn_id, active.question, {...});
  }
}, [sessionQuery.data, sessionId]);
```

【判断】服务端 session 和前端 `messages` 是两套状态；刷新、active attach、settle、重试之间靠 effect/ref 补。用户看到的行为问题不是单点 bug，而是状态所有权混乱的症状。

### 4.3 useTurnStream 是 turn-scoped 状态机

【实现事实】`useTurnStream` 用 `useReducer` + 多个 ref 管理流式状态；`start` 里包含重连、TURN_NOT_FOUND 回退、terminal snapshot 和 clear。

**Evidence** `web-next/src/features/chat/useTurnStream.ts:61-102`

```ts
function reducer(state: State, action: Action): State {
  switch (action.type) {
    case "start":
      return { ...initial, streaming: true, question: action.question, turnId: action.turnId, status: "在翻书" };
    ...
    case "delta":
      return { ...state, text: state.text + action.text };
    ...
  }
}
```

【判断】这个 hook 本身可以保留为“transport adapter”，但它不该同时承担 session 读模型、pending ask、citation、session list 等职责；这些应该在 projection 层。

## 5. 后台任务与鉴权

### 5.1 知识库 job 是临时实现

【实现事实】`_jobs` 是 dict，`_submit_job` 用后台线程和轮询；它不是通用的 job registry，也没有 owner、输出 ring、完成通知或取消协议。

**Evidence** `src/bookfriend/server.py:624-666`

```python
_jobs: dict[str, dict[str, Any]] = {}
...
def _submit_job(book_id, kind, busy_detail, work):
    ...
    job = {
        "job_id": job_id,
        "book_id": book_id,
        "kind": kind,
        "status": "running",
        ...
    }
```

### 5.2 鉴权不是用户体系

【实现事实】`InternalAuthMiddleware` 校验 HMAC 时间戳/nonce/signature，只用于 Java→Python 服务间调用；没有 user/tenant/session ownership。

**Evidence** `src/bookfriend/internal_auth.py:98-127`

```python
class InternalAuthMiddleware:
    """Java → Python 的服务间鉴权。"""
    ...
    if scope.get("type") != "http" or not self.secret:
        await self.app(scope, receive, send)
        return
    path = str(scope.get("path", ""))
    if path in self.exempt:
        await self.app(scope, receive, send)
        return
```

【判断】后期 SaaS 需要的是 principal/tenant/authorization，而不是再给 HMAC 加一个 header。这个边界必须进入目标架构。

## 6. 哪些资产应该保留

【判断】以下不是“补丁”，而是领域资产，迁移时应保留并重新挂到新 runtime：

- turn_start/snapshot 的恢复思路（可升级为完整事件日志）
- `_active_turn_payload` 的 active attach 语义
- 引用抽取/校验、observed spans、stale corpus 判定
- 章节检索、read_chapter、book map、knowledge、reader profile
- SSE `Last-Event-ID` 断线续流
- Playwright/Vitest/pytest 的验收资产

## 7. 结构性问题清单（不是 bug 列表）

| # | 问题 | 根因 | 影响 |
|---|---|---|---|
| CUR-P1 | 四个状态源 | meta JSON + JSONL + TurnRuntime + React state | 刷新/重试/多标签行为靠补丁 |
| CUR-P2 | turn 级日志 | 没有 step/assistant/tool 事件 | 不能真正 replay/fork/投影 |
| CUR-P3 | 单体 Agent | `run_question` 承担所有策略 | 新能力只能加分支 |
| CUR-P4 | 生产工具管线未接线 | 有 domain pack registry（V1-10a），但生产 turn 仍直连 `BookTools` | timeout/并行/审批只在 harness 侧，尚未进入生产 |
| CUR-P5 | LLM 具体类 | 没有 adapter seam | provider/模型选择难扩展 |
| CUR-P6 | 读模型手拼 | 没有 projection | API 与 UI 强耦合 |
| CUR-P7 | 进程内状态 | 没有 store/registry 接口 | 不能多进程/SaaS |
| CUR-P8 | job 临时实现 | 没有 JobRegistry | 后台任务不可观察/不可恢复 |

## 8. 本页读过的文件

- `src/bookfriend/server.py`（全局状态、turn 生命周期、session API、job、SSE）
- `src/bookfriend/turns.py`
- `src/bookfriend/session.py`
- `src/bookfriend/sessions.py`
- `src/bookfriend/agent.py`（`run_question`、`_run_research`、工具/质量分支）
- `src/bookfriend/tools.py`
- `src/bookfriend/internal_auth.py`
- `src/novel_harness/llm.py`
- `web-next/src/features/chat/BookPage.tsx`
- `web-next/src/features/chat/useTurnStream.ts`
