# web/src/components/ChatView.tsx

- sha256: a6bbb411d3b7d1eca68db8f4d9a8c0fa1c1f6df27ab6c855fc3e28894211e8fa
- category: code
- loc: 1707
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

书籍聊天主界面：加载与新建会话、以 SSE 流式接收回答（status/delta/reasoning/process/heartbeat）、断线续传与重试、停止与继续、lab 模式的上下文压缩面板、原文引用抽屉（回读章节并校验一致性），并在 lab 模式挂载知识库面板。

## 关键实现

- 懒加载与工具：`KnowledgePanel` 用 `lazy()`（L33）；`uniqueCitations` 按章/行/quote_hash 去重且优先保留 quoted（L45-L61）；`readerCitations` 只取 quoted 前 3 条（L63-L67）；`normalizeCitationText` 去行号与标点后再比对（L69-L73）；`errorMessage` 按 `kind` 映射中文提示（L75-L94）。
- `RichText`（L121-L152）：按空行切段，整段 `>` 渲染 `blockquote`，`**` 包裹渲染 `strong`。
- `ProcessPanel`（L172-L284）：运行中每秒刷新计时（L201-L207）；`compact` 模式只输出单行状态（L215-L226）；`processSummary` 拼装当前步骤与耗时（L154-L170）。
- `MessageRow`（`memo`，L286-L379）：reader 模式只展示引用原句的引用及"本轮未引用原句/未查原文"提示（L342-L358）；`cancelled/failed` 时显示说明并强制展开过程面板（L307-L310、L364-L375）。
- `CitationDrawer`（L421-L577）：记录并在关闭时归还焦点（L443-L453），Esc 关闭加 Tab 焦点环（L455-L480），`readChapter` 取 ±3 行后用 `mismatch` 标记引用与正文不一致（L482-L511）。
- `loadSession`（L643-L747）：`loadGenerationRef` 代次守卫防竞态（L644-L647），过滤 cancelled/error 且与下一轮同问题的重复 turn（L655-L661），再按 turn 组装消息与 `pendingAsk/staleHistory/retryText`。
- 首次进入（L749-L780）：优先选 `answered_count ?? message_count > 0` 的会话，否则 `createSession` 后加载。
- 流式渲染（L805-L862）：delta 与 reasoning 各自用 `requestAnimationFrame` 合帧写 ref 与 state，避免逐 token 重渲染。
- `runTurn`（L930-L1157）：`crypto.randomUUID` 生成 turnId（L980-L983），`handleEvent` 分发 9 类事件，`done` 时按 `data.ask && !data.answer` 分流（L1011-L1032）；重连最多 3 次并靠 `resumeTurnStream + Last-Event-ID` 续传（L1073-L1131）。
- 停止与压缩：`stop` 先本地冻结再 `cancelSession`，`settled` 为真时重载会话（L1159-L1189）；`compactNow` 展示压缩前后 token（L1191-L1217）。
- 渲染分支：非 ready 走等待页（L1241-L1266）；lab 模式头部有知识库/上下文档位（L1352-L1393）与上下文面板（L1394-L1523）。

## 依赖与契约

依赖 `../api` 的 `streamMessage/resumeTurnStream/getSession/listSessions/createSession/cancelSession/compactSession/getSessionContext/readChapter` 及 `../types` 各类型；props 为 `{ detail: BookDetail; labMode: boolean; onBack: () => void }`（L35-L39）。SSE 事件契约定义见 `api.ts` 的 `StreamEvent`。

## 风险与边界

- 单文件 1707 行、约 30 个状态，闭包内多处引用 `streaming/cancelling` 等 state，改动易引入竞态。
- 重连的致命错误判定依赖后端中文文案正则（L1115-L1122），后端改文案会使重试语义失效。
- reader 模式"本轮有引文未回读原文"依赖回答正文包含"按记忆保留"（L353-L358），属文案耦合。
- `freezeLiveTurn` 在 abort 与 catch 两条路径都可能触发，仅靠 ref 清空去重；`stop()` 与流异常并发时执行顺序敏感（L1132-L1145、L1159-L1189）。
