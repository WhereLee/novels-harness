# web-next/src/features/chat/progress.test.ts
- sha256: efe857cacbf05168f29999ae21a72d5963eb2cc9561be79aa9acae2028ff5aaa
- category: code
- loc: 91
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
`progress.ts` 的单元测试：锁定各工具的中文标签与细节格式、超长细节截断，以及按回合分组与完成状态判定。

## 关键实现
- 测试夹具（L5-L32）：`assistantCall` 构造 `assistant/message` 条目（单条 `tool-call` 块，`seq` 固定 2）；`resultEntry` 构造 `tool/result` 条目，携带 `toolCallId` 与空文本。
- `describeTool` 断言（L34-L66）：覆盖 `search_text` 两种形态（带章号 `"「铜铃」 · 第 2 章"`）、`read_chapter` 带与不带行区间、`web_search`、`ask_user`，以及未知工具回退到原名、非 JSON 参数返回空细节。
- 截断断言（L68-L73）：40 个「很」字的 query 输出为 `「` + 24 字 + `…」`，锁定 `DETAIL_LIMIT`。
- `stepsByTurn` 断言（L76-L90）：同一回合两个调用，只有收到结果事件的那个为 `done`，另一个保持 `running`；未出现的回合 `map.get(1)` 为 `undefined`。

## 依赖与契约
- 依赖 `vitest` 与 `../../harness/contract` 的 `TranscriptEntry` 类型，测试数据必须满足该类型（如 `message.content` 数组）。
- 断言直接绑定中文文案，属文案契约：改动 `describeTool` 的标签会同时让本测试失败。
- 与 `TurnProgress` 的展示契约：`detail` 为纯字符串，格式由这些断言固定。

## 风险与边界
- 未覆盖 `update_reading_profile` 分支、空工具名回退「调用工具」分支，以及 `read_chapter` 中 end 非法的边界。
- 分组用例只验证单一回合与一次结果，未覆盖多回合、重复 id、结果先于调用到达等顺序组合。
- 夹具中 `seq` 与 `turn` 固定值，若 `TranscriptEntry` 类型新增必填字段，此处需同步修改。
