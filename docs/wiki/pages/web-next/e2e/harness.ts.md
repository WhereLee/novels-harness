# web-next/e2e/harness.ts
- sha256: 4d293b71f77820bbdbf93baf464e3b903cb8a949f699d25b5617b3a5fc70a704
- category: code
- loc: 484
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
Playwright 测试支撑库：提供直连后端 API 的夹具（列书、列会话、建会话、删会话、挑选具备引用或长回答的会话）、错误收集器，以及可编程的 WebSocket mux 模拟器 `MuxMock` 和提交接口拦截器 `mockSubmit`，用于在确定性状态下驱动 UI。

## 关键实现
- API 夹具：`listBooks`（L13-L17）拒绝非 2xx；`listSessions`（L19-L28）非 2xx 返回空数组；`createSession`（L117-L127）POST 空对象；`deleteSession`（L129-L137）断言 ok。
- 会话挑选：`pickSession`（L30-L52）按 `requireAnswered` 优先有回答的会话，找不到时退化为首个会话；`pickSessionWithCitations`（L70-L95）扫每本书前 25 个会话的 journal，匹配 `kind === "quoted"`；`pickLongSession`（L97-L115）扫前 30 个会话，匹配 `answer_chars >= 600`。
- `journal`（L60-L68）：GET `/api/sessions/{id}/journal`，非 2xx 返回空数组，只取 `entries`。
- `trackErrors`（L139-L148）：注册 `pageerror` 与 `console`（仅 error 级）累积字符串数组。
- 投影补丁构造器：`transcriptPatch`/`activePatch`/`latestPatch`/`askPatch`/`listPatch`（L202-L261），其中 `listPatch` 为缺失字段填默认值（`tool_result_count: 0`、`status: "idle"` 等）。
- 条目构造器：`userEntry`（L263-L279）写 `type: "user/message"` 并带 `message.id` 作为 clientMessageId；`assistantEntry`（L281-L297）写 `type: "assistant/message"` 与可选 `turnStatus`。
- `MuxMock.install`（L318-L341）：用 `page.routeWebSocket("**/api/remote.mux")` 接管连接，收到 `open` 即回基线，收到 `accept` 时校验 generation/seq 一致才标记 accepted。
- `MuxMock.open`（L343-L395）：每次连接 `generation += 1`，`seq` 取历史最大条目 seq，snapshot 固定 5 个投影键并附 header（含 delegationDepth、metadata.corpusFingerprint 等字段）。
- `emit`（L397-L414）：seq 自增后只向已 accepted 的 socket 广播 item，发送异常被吞掉。
- `emitTranscript`（L416-L437）：更新内部 state 并只推送被显式传入的投影（`"active" in extra` 形式），便于复现「部分投影未变」的场景。
- `MuxMock.turn`（L449-L460）生成 TurnView；`mockSubmit`（L463-L484）拦截 `POST /api/harness/sessions/*/messages`，把请求体交给回调后统一返回 202 `{accepted:true}`。

## 依赖与契约
依赖 `@playwright/test` 的 `expect`、`APIRequestContext`、`Page`，使用 `page.routeWebSocket` / `page.route`（Playwright 的 WebSocket 路由能力）；后端接口契约：`/api/books`、`/api/harness/books/{id}/sessions`、`/api/harness/sessions/{id}`、`/api/sessions/{id}/journal`、`/api/harness/sessions/*/messages`、WebSocket `/api/remote.mux`；帧格式与 `src/harness/contract.ts` 同构（open/item 帧、`viewSchema: "transcript.v2"` 等）。

## 风险与边界
`MuxMock` 从不发送 end/error 帧，也从不触发修复页，故丢帧与终态路径无法由 e2e 覆盖；`emit` 依赖 `seq` 单调递增，若用例把旧条目重新 emit 会造出重复 seq；`pickSessionWithCitations`/`pickLongSession` 依赖磁盘上已有的历史数据，全新环境必然失败；`mockSubmit` 无条件 202，无法验证 4xx/5xx 的 UI 分支，除非用例自己再注册 route 覆盖（如 stream-states 的错误用例）。
