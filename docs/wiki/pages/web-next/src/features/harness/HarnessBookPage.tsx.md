# web-next/src/features/harness/HarnessBookPage.tsx
- sha256: 80ef8123fc41e92ff299d25215eef031eeb857d5bbe14a2ab5dd6d22ead75c1b
- category: code
- loc: 616
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
书籍会话页容器：按路由 bookId/sessionId 拉取书目与会话列表，负责自动选中或自动新建会话、删除会话后的路由回退，并把会话流状态渲染成读者视图（消息列表、进行中的回答草稿、ask 卡片、错误横幅、输入区、引用抽屉）。

## 关键实现
- `HarnessBookPage`（L43-L207）：两个 `useQuery`（L51-L60）分别取 `getBook` 与 `listHarnessSessions`；`create` 变更（L62-L73）成功后 invalidate 会话列表并 replace 跳转；`rowsToMessages`（L39-L41）把行转成 `SessionSummary`。
- 自动选择副作用（L114-L136）：无 sessionId 且不在创建中时，优先 `?session=` 命中项，否则 `rows[0]`，都没有才置 `creatingRef` 并触发 `createSession`，防止重复创建。
- 删除：`remove` 变更（L82-L103）用 `pendingDelete` 驱动 `Modal`（L176-L204）二次确认；被删会话正是当前会话时跳到剩余首个或回书籍根路径。
- 错误/加载分支（L138-L159）：查询失败显示「打开失败」，缺 book 或 sessionId 时显示「正在打开会话…」。
- `HarnessBookShell`（L221-L481）：`useSessionRuntime(sessionId)` 提供 `state/submit/cancelTurn`；`readerMessages`、`activeTurn`、`assistantDraft`、`pendingAsk` 派生渲染数据（L245-L255）。
- 吸底滚动（L264-L282）：`stickRef` 在会话切换时复位为 true；`followScroll`（L277-L282）用 `scrollHeight-scrollTop-clientHeight < 64` 判定是否继续跟随。
- 提交与停止：`send`（L296-L302）去空白并置 stick；`stop`（L304-L313）加 `cancelling` 防重入，失败写 `stopError` 并上抛给父级横幅。
- 运行结束刷新（L284-L288）：`wasRunning` 由真变假时调用 `onSessionsChanged` 刷新会话列表。
- 渲染：topbar（L342-L368）、Radix Dialog 移动抽屉（L374-L387）、消息列表含进行中草稿卡（L401-L428）、ask 选项按钮直接 `submit(option)`（L429-L451）、错误横幅（L452-L456）、`Composer`（L460-L468）在 ended 时禁用。
- `readerMessages`（L483-L616）：只保留 user/assistant 条目，`turnStatus` 优先、否则用 latestTurn 的 interrupted/status 决定状态；终止态（cancelled/interrupted/failed/error/aborted）即使无正文也产出消息，但每轮只留一条；结尾按 latestTurn 补一条 `stopped-${turn}`，再把 `stepsByTurn` 与 `ended_at-started_at` 时长回填到最后一条 assistant 消息。

## 依赖与契约
`@radix-ui/react-dialog`、`@tanstack/react-query`、`react-router-dom`（useParams/useNavigate/useSearchParams）；`../../api` 的 `getBook`；`../../harness/views` 的 activeTurn/assistantDraft/pendingAsk/reasoningOfMessage/textOfMessage/transcriptEntries；`../../harness/sessionsApi`；`useSessionRuntime`；子组件 CitationDrawer、SessionSidebar、Composer、MessageRow、ReasoningNote、RichText、TurnProgress、ModelPicker、Modal；路由形如 `/books/:bookId/sessions/:sessionId`。

## 风险与边界
条目类型用字符串比较（`"assistant/message"`、`"user/message"`），协议改名会导致消息全部消失；`readerMessages` 对 entry 大量 `as never`/`as { turn?: number }` 断言，绕过类型检查；自动创建依赖 `sessionsLoading` 与 `creatingRef`，会话列表请求失败时不会重试创建；`messages` 以 `${message.id}-${index}` 作 key，seq 相同但内容变化时依赖 index 才区分。
