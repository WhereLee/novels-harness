# 14 · 当前项目架构考古

> 本页只描述当前仓库的事实，不评价 DSH。所有结论都引用本仓库源码；对 DSH 的对照放在 `15-current-gap.md`。
> 目标：回答“我们现在的 harness 实际是什么形状、状态归谁、为什么继续加功能会变成补丁”。
>
> **V1-10b cutover（2026-12-12）**：聊天主路径已切到 harness；旧 `TurnRuntime`/`SessionMeta`/`BookPage`/`useTurnStream`/`novel_harness.llm`/旧 SSE 路由已删除或只读保留。本页保留 pre-cutover 考古结论，删除项以新 harness 路径替代并标注；`agent.py` 仅 knowledge eval/prior selection 仍在使用（D-57）。

## 1. 结论摘要

| # | 结论 | 证据 |
|---|---|---|
| CUR-01 | 聊天运行时是 `ProductionHarness` + harness projection API；旧 server 仅保留 book/knowledge/ingest/journal | `src/bookfriend/app/runtime.py:109-180` |
| CUR-02 | 一个 turn 的生命周期由 `AgentLoop` + durable event log 驱动；浏览器经 mux 读 projection | `src/bookfriend/harness/agent/loop.py:99-140` |
| CUR-03 | 会话持久化是 append-only JSONL 事件日志；turn/step/assistant/tool 都是 durable 事件 | `src/bookfriend/harness/session/session.py:37-80` |
| CUR-04 | 会话状态归 event log + projection registry；前端只读 projection store | `src/bookfriend/harness/api/controller.py:27-60`, `web-next/src/harness/store.ts:45-70` |
| CUR-05 | knowledge agent 仍是单类 `BookFriendAgent`，`run_question` 承担知识评测/prior selection（D-57） | `agent.py:450-466` |
| CUR-06 | 工具分发在 domain pack registry（V1-10a）：`BookTools.execute` 只做 registry 查询与旧错误契约适配 | `src/bookfriend/tools.py:87-104`, `src/bookfriend/domains/novel/pack.py` |
| CUR-07 | LLM 唯一路径 = `LlmRuntime` + compat 门面；旧 `novel_harness.llm` 已删除 | `src/bookfriend/harness/llm/runtime.py:144-170`, `src/bookfriend/harness/llm/compat.py:343-352` |
| CUR-08 | 前端消费 harness projection store/mux；旧 `BookPage`/`useTurnStream` 已删除 | `web-next/src/features/harness/HarnessBookPage.tsx:36-60`, `web-next/src/harness/useSessionRuntime.ts:12-40` |
| CUR-09 | 后台任务已迁到 `JobRegistry`；knowledge job 仍使用 server 侧 job 轮询端点 | `src/bookfriend/harness/jobs/registry.py:110-125` |
| CUR-10 | 鉴权是 Java→Python 的 HMAC 中间件，不是用户/租户身份体系 | `internal_auth.py:98-184` |
| CUR-11 | 当前仍有值得保留的领域资产：turn 恢复、引用校验、book map、检索工具、阅读档案 | `agent.py`, `tools.py`, `book_map.py`, `evidence.py` |

## 2. 运行时拓扑

### 2.1 进程级运行时

【实现事实】`ProductionHarness` 持有 LlmRuntime、JsonlSessionPersistence、HarnessSessionService、session→book 索引与每会话 `BookSessionRuntime`；旧 server 的 turn runtime/SSE 全局已删除。

**Evidence** `src/bookfriend/app/runtime.py:109-130`

```python
class ProductionHarness:
    """Process-wide session registry, projection service, and LLM routes."""

    def __init__(
        self,
        library: Library,
        *,
```

【判断】进程仍是运行时边界，但 live 状态已收敛到 harness；`Session`/`ProjectionRegistry`/`JobRegistry` 都是可替换 seam，重启恢复靠 durable 日志。

### 2.2 一个 turn 如何运行

【实现事实】`POST /api/harness/sessions/{id}/messages` 校验后调用 `ProductionHarness.submit` → `AgentLoop.followup`；turn 生命周期由 AgentLoop 写成 session 级 durable 事件，浏览器经 mux 读 projection，不再有 SSE attach。

**Evidence** `src/bookfriend/app/routes.py:14-29`

```python
    @router.post("/api/harness/sessions/{session_id}/messages")
    def submit_message(session_id: str, body: dict) -> JSONResponse:
        text = str(body.get("text") or "").strip()
        if not text:
            raise HTTPException(status_code=400, detail="text must not be empty")
        try:
            harness.submit(session_id, text)
        except SessionBusy as error:
            raise HTTPException(status_code=409, detail=str(error)) from None
```

【判断】turn 状态是 session append-only log 的一部分；重启恢复不依赖草稿快照，reader 只读 projection。

### 2.3 会话持久化

【实现事实】会话日志是 append-only JSONL；每个 turn/step/assistant/tool 事件都持久化并在 checkpoint 前 flush；旧 `SessionStore` 与 750ms `turn_snapshot` 已删除（V1-10b）。

**Evidence** `src/bookfriend/harness/session/session.py:37-60`

```python
class Session:
    """An event-sourced session.

    ``append`` validates the complete batch, writes it through the optional
    sink, and only then commits it to memory. This local JSONL implementation
    chooses a transactional append instead of DSH's asynchronous best-effort
    observer; durability still belongs to ``flush``.
    """

    def __init__(
        self,
        header: SessionHeader,
        events: Iterable[SessionEvent] = (),
        *,
        inherited_event_count: int = 0,
```

【判断】崩溃恢复由 `open_turn_closers` 补齐未闭合 tail；reader 从投影派生，不再依赖草稿快照。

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

**Evidence** `src/bookfriend/tools.py:87-104`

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

【实现事实】聊天与知识任务都走 `LlmRuntime`；旧调用方通过 `harness/llm/compat.py` 的 `ChatClient` 门面调用，底层仍是 runtime 的 Responses/Chat adapter；`novel_harness/llm.py` 已删除。

**Evidence** `src/bookfriend/harness/llm/compat.py:380-403`

```python
class ChatClient(_Client):
    """Legacy-shaped client used by non-agent knowledge tasks."""

    protocol = "chat_completions"


def make_client(
    provider: _Provider,
    model: _Model,
    protocol: str | None = None,
    *,
    fallback: bool | None = None,
) -> ChatClient:
    del protocol, fallback
    return ChatClient(provider, model)
```
```

【判断】compat 只保留旧方法形状；协议选择、retry/fallback、usage 归一化都在 harness runtime。

## 4. API 与前端状态

### 4.1 API 是手工组装读模型

【实现事实】会话读取面是 harness projection API：`HarnessSessionService` 拥有 session、fold cache 与 listener；旧 `GET /api/sessions/{id}` 手工组装已删除。

**Evidence** `src/bookfriend/harness/api/controller.py:27-45`

```python
class HarnessSessionService:
    """Read model owner. One instance owns one process's sessions."""

    def __init__(
        self,
        registry: ProjectionRegistry | None = None,
        authorizer: Authorizer | None = None,
    ) -> None:
        self.registry = registry or default_registry()
        self.authorizer = authorizer
        self._sessions: dict[str, Session] = {}
        self._generation = 0
```

【判断】读模型由 projection registry 派生，API 不再手工拼 payload；新增 UI 状态走 projection key，不改 server 路由形状。

### 4.2 前端只读 projection

【实现事实】`HarnessBookPage` 不再把 transcript 复制进本地 messages；消息由 `useSessionRuntime` 的 projection store 提供，提交走 `runtime.submit`，引用/停止/ask 都从同一状态派生。

**Evidence** `web-next/src/features/harness/HarnessBookPage.tsx:36-50`

```tsx
export function HarnessBookPage() {
  const { bookId = "", sessionId } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const creatingRef = useRef(false);
  const [errorBanner, setErrorBanner] = useState("");
```

【判断】服务端事件日志是唯一 transcript；没有 effect 同步本地 messages，刷新/重连由 projection runtime 处理。

### 4.3 projection runtime 是状态机

【实现事实】`useSessionRuntime` 用 `useSyncExternalStore` 订阅 `SessionRuntime.store`；`connect/dispose` 管理 mux 生命周期，`submit/cancelTurn` 是唯一写入口。

**Evidence** `web-next/src/harness/useSessionRuntime.ts:12-30`

```ts
export function useSessionRuntime(sessionId: string): SessionRuntimeHandle {
  const runtime = useMemo(() => new SessionRuntime(sessionId), [sessionId]);
  const subscribe = useCallback(
    (listener: () => void) => runtime.store.subscribe(listener),
    [runtime],
  );
  const getSnapshot = useCallback(() => runtime.store.getState(), [runtime]);
  const state = useSyncExternalStore(subscribe, getSnapshot, getSnapshot);
```

【判断】store 只消费 projection；不再承担 turn-scoped SSE 重连/TURN_NOT_FOUND 回退等旧逻辑。

## 5. 后台任务与鉴权

### 5.1 后台 job 已统一

【实现事实】通用后台任务走 `JobRegistry`（状态机/owner fence/output ring/完成通知/取消）；知识库构建仍使用 server 侧 knowledge job 轮询端点。

**Evidence** `src/bookfriend/harness/jobs/registry.py:110-125`

```python
class JobRegistry:
    """Process-wide in-memory registry serving one composition."""

    def __init__(
        self,
        *,
        agents: Callable[[str], Any | None] | None = None,
        retain_bytes: int = DEFAULT_RETAIN_BYTES,
        settled_retain_bytes: int = DEFAULT_SETTLED_RETAIN_BYTES,
```

【判断】job 状态与输出已有 durable 投影；旧 `_jobs` dict + thread 只余 knowledge job 轮询路径。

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
- mux generation/seq repair 断线恢复（替代 SSE `Last-Event-ID`）
- Playwright/Vitest/pytest 的验收资产

## 7. 结构性问题清单（不是 bug 列表）

| # | 问题 | 根因 | 影响 |
|---|---|---|---|
| CUR-P1 | 四个状态源 | meta JSON + JSONL + TurnRuntime + React state | 刷新/重试/多标签行为靠补丁 |
| CUR-P2 | turn 级日志 | 没有 step/assistant/tool 事件 | 不能真正 replay/fork/投影 |
| CUR-P3 | 单体 Agent | `run_question` 承担所有策略 | 新能力只能加分支 |
| CUR-P4 | 已解决（V1-10b） | 生产 turn 经 domain pack registry 派发，旧 if/else 已删 | timeout/并行/审批由 harness 工具管线承担 |
| CUR-P5 | 已解决（V1-10b） | LLM 唯一路径 `LlmRuntime` + compat 门面 | provider/模型路由由 route plan 承担 |
| CUR-P6 | 已解决（V1-10b） | projection registry + harness API | API/UI 只读投影 |
| CUR-P7 | 部分解决 | Session/Projection/Job seam 已存在；多进程 lease 仍后置 | 单进程部署仍由 git revert + 日志恢复兜底 |
| CUR-P8 | 已解决（V1-09/10b） | `JobRegistry` + `jobCatalog` 投影 | 后台任务可观察/可取消/可恢复 |

## 8. 本页读过的文件

- `src/bookfriend/server.py`（全局状态、turn 生命周期、session API、job、SSE）
- `src/bookfriend/turns.py`
- `src/bookfriend/session.py`
- `src/bookfriend/sessions.py`
- `src/bookfriend/agent.py`（`run_question`、`_run_research`、工具/质量分支）
- `src/bookfriend/tools.py`
- `src/bookfriend/internal_auth.py`
- `src/novel_harness/llm.py`（已删除）
- `web-next/src/features/chat/BookPage.tsx`（已删除）
- `web-next/src/features/chat/useTurnStream.ts`（已删除）
