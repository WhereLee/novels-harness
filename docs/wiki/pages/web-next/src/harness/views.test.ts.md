# web-next/src/harness/views.test.ts
- sha256: b388bb934833daa0c661a348f9da1aae12ed1bfa93366e21064e02fa5995db7a
- category: code
- loc: 348
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
`./views` 派生视图函数的单元测试：会话消息映射、待发回声合并、草稿抑制、会话摘要与 pendingAsk、渲染窗口裁剪、文本/思考块拼接、任务目录合并与生命周期签名、任务行能力判定。

## 关键实现
- `storeWith`（L20-L36）：先 `proposeBaseline` 再 `acceptBaseline`，构造 seq=4 的 live store，作为全部视图用例的输入。
- 会话视图（L38-L142）：断言消息 id 为 `seq:<n>`、用户条目携带 `clientMessageId`；`addPending` 立刻多出一条 `pending:c1` 且 `pending:true`，收到包含同 clientMessageId 的持久条目后回声消失且总数仍为 3。
- 双标签一致性（L90-L141）：两个独立 store 应用同一 seq=5 补丁后，cursor、条数与消息 id 序列完全一致。
- 草稿视图（L144-L171）：active text 为 "typing" 时返回该文本；若最后一条持久 assistant 文本与之相同则返回 null；若最后一条持久条目是用户消息则仍返回草稿；无活动轮时 `assistantDraft`/`activeTurn` 均为 null。
- 投影视图（L173-L225）：`sessionSummary` 暴露 id 与 message_count，`pendingAsk` 原样透出问题与选项；`renderWindow(messages, 200)` 对 250 条截断为后 200 条、hidden=50，首尾 id 为 `seq:51`/`seq:250`，不足上限时 hidden=0；`textOfMessage` 只拼 text 块、`reasoningOfMessage` 只拼 reasoning 块。
- 任务目录（L227-L305）：无实时列表时按持久行输出 `source:"durable"` 并保留 cause/detail；有实时列表时同 jobId 以 live 覆盖（状态、output）而持久独有行保留；`jobCatalogSignature` 对 entries 生成 `id:status` 的逗号串。
- 任务行能力（L308-L348）：`jobRowObservable` 对 live 行恒真、durable 行恒假；live 且已结束但 output 全零时判定为不可观察；`jobRowKillable` 只在 live 且 running 时为真。

## 依赖与契约
依赖 `vitest`、`./store` 的 `ProjectionStore`、`./views` 导出的 conversation/assistantDraft/pendingAsk/activeTurn/sessionSummary/renderWindow/textOfMessage/reasoningOfMessage/mergeJobRows/jobCatalogEntries/jobCatalogSignature/jobRowObservable/jobRowKillable，以及 `./testing` 的 `assistantEntry`、`makeItem`、`makeSnapshot`、`userEntry`；测试夹具的 seq/代约定与 `ProjectionStore` 的连续性规则一致。

## 风险与边界
用例直接写出 `stateVersion: 2` 与 `viewSchema: "transcript.v2"` 字面量，契约版本变更时需同步修改；`jobRowObservable` 的「output 全零即不可观察」判定只由 L340-L347 一个用例覆盖，语义变更影响面大但覆盖窄；文件 L306-L307 存在连续空行，说明该段用例是后期追加；「两个标签」用例只模拟两个内存 store，未涉及真实多进程或服务端广播。
