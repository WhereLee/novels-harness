# web-next/src/features/harness/SubagentPanel.tsx
- sha256: 91b4a538be5e8c14f3eb2efd2f5a903c89fca1d9a8412f3414df9fc8ea71e11d
- category: code
- loc: 275
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
子代理面板：列表展示投影目录中的子代理与实时接口返回的运行状态，选中后在面板内嵌一个独立会话视图（复用 `useSessionRuntime` 连接子会话），支持以 steer 方式发消息、请求停止并查看截断后的消息窗口。

## 关键实现
- `roleLabel`（L22-L26）：user→输入、tool→工具、其余→子代理。
- `SubagentPanel`（L28-L146）：props 为 `sessionId`、`cursor`、`children`（`SubagentCatalogEntry[]`）；`signature` 由 `${childId}:${name}` 拼接（L40），作为列表变化比较键。
- 拉取（L44-L71）：`refresh` 与首次副作用都以 `requestId` 递增丢弃过期响应；副作用依赖 `[sessionId, signature]`，并用 `live` 标志防卸载后写状态。
- 游标驱动（L73-L80）：cursor 变化且 `children` 非空时延迟 120ms 刷新，合并密集更新。
- 行合并（L82-L86）：`mergeSubagentRows(children, list)`；`selectedChild` 从合并结果中查回，选中项被移除时自然退化为 null。
- 头部（L94-L103）：显示子代理总数与 `运行 running/limit`；列表项带 `data-agent`、`data-status`、`aria-pressed`（L110-L130）；空态「还没有子代理」（L131-L133）。
- `SubagentChildPane`（L148-L275）：`useSessionRuntime(child.childId)` 建立子会话数据流（L159）；`conversation(state)` 与 `renderWindow(messages, 60)` 只渲染最近 60 条并显示被折叠条数（L163-L164、L219-L223）。
- 状态展示：`subagentRunView(state)` 取 run，`status` 缺省 "idle"，`stopReason` 与 `interrupted` 作为独立 chip 展示（L165-L166、L205-L209）。
- 交互：`send`（L169-L181）调用 `sendSubagentMessage(sessionId, child.name, text, "steer")`，成功后清空草稿并 `onChanged`；`stop`（L183-L194）调用 `interruptSubagent` 并提示「已请求停止」；输入框 Enter（无 Shift）直接发送（L247-L252）；停止按钮仅在 `status === "running"` 且非 busy 时可用（L264-L271）。
- 连接提示（L234-L236）：store 处于 connecting/reconnecting 时显示连接状态文本。

## 依赖与契约
`../../harness/subagentApi` 的 `fetchSubagents`、`interruptSubagent`、`sendSubagentMessage`、`SubagentList`；`../../harness/views` 的 `conversation`、`mergeSubagentRows`、`renderWindow`、`subagentRunView`、`SubagentPanelRow`；`../../harness/useSessionRuntime`（同一 hook 也服务于主会话页）；`../../harness/contract` 的 `SubagentCatalogEntry`；面板以 `data-testid="subagent-panel"` / `subagent-pane` / `subagent-transcript` 与 e2e 测试约定。

## 风险与边界
`useSessionRuntime` 为每个选中的子代理各建一条连接，切换子代理不会复用，多个子代理同时打开会产生多条并行流（key 采用 childId 使切换即重建）；`send` 使用固定 "steer" 模式，其他投递模式未暴露；`onChanged` 只刷新列表而不刷新子会话本身；busy 标志覆盖整个发送/停止流程，网络悬挂时会一直禁用按钮；面板与子会话共享 `cursor` 参数用于节流，主会话游标推进会带动子代理列表重复拉取。
