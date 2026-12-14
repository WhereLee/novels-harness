# web-next/src/harness/useSessionRuntime.ts
- sha256: 2b6a009311dc4d30ff6a2eb3551a7c76da86932d6c1c2846e78d980f1da1a13d
- category: code
- loc: 36
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
把 `SessionRuntime` 接入 React 的 hook：按会话创建运行时实例、订阅 store 变化得到最新投影状态，并在挂载期建立连接、卸载期释放。

## 关键实现
- 返回类型（L5-L10）：`SessionRuntimeHandle = { runtime, state, submit, cancelTurn }`。
- 实例化（L13）：`useMemo(() => new SessionRuntime(sessionId), [sessionId])`，会话 id 变化即换新实例与新 store。
- 外部存储订阅（L14-L19）：`subscribe` 与 `getSnapshot` 均以 `runtime.store` 为源，`getState` 同时作为客户端快照与服务端快照传入 `useSyncExternalStore`。
- 连接生命周期（L21-L24）：effect 内 `runtime.connect()`，清理函数 `runtime.dispose()`；依赖 `runtime`，故换会话会重建连接。
- 方法转发（L26-L33）：`submit` 与 `cancelTurn` 用 `useCallback` 绑定到当前 `runtime`。
- 返回（L35）：四元组交给页面消费。

## 依赖与契约
- 依赖 `./runtime` 的 `SessionRuntime` 与 `./store` 的 `ProjectionState`。
- 由 `HarnessChatPage.tsx` L37 使用，页面据此读取 `state.status/pending/cursor/generation/repairs/lastError/endReason`。
- 契约：`store.getState()` 必须返回稳定引用，否则 `useSyncExternalStore` 会因快照不等而反复重渲染（实现侧责任，本文件假定其满足）。

## 风险与边界
- `StrictMode` 下 effect 会挂载-卸载-再挂载，`connect()` 与 `dispose()` 必须幂等且可重建；`SessionRuntime` 未在本文件内做保护。
- `useMemo` 不保证跨渲染复用实例，若父级以不稳定参数渲染导致卸载重挂，连接会重建并可能丢失实时增量。
- 未处理 `sessionId` 为空串的情形，`SessionRuntime` 仍会构造 `.../sessions//messages` 一类路径。
