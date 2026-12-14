# src/bookfriend/app/citations.py
- sha256: f8f55e3f0c52be011b64b24d446efa1827789c502af8939bd68b7151cd20c1e5
- category: code
- loc: 152
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 实现两个回合策略：按回合附加读者引用（citations）与把 ask_user 结论转为回合结束。
- 从工具调用/结果事件中抽取观察跨度（spans），结合答案中的引号文本做标注与排序。
- 在回合停止时写入 citation/attached 与 ask/request 会话事件。

## 关键实现
- `_QUOTE_RE`（L19）：匹配中英文引号包裹的文本。
- `quoted_texts`（L22-L30）：提取长度在 [min_len, 200] 内且去重保序的引号内容，默认 min_len=8。
- `_text_of`（L33-L43）：拼接消息 content 中 type 为 text 的块文本。
- `_result_observation`（L46-L54）：把工具结果消息文本解析为 JSON，失败或无文本返回 None。
- `TurnCitationsPolicy`（L57-L149）：持有 session 与按回合记录的 ask 字典。
- `_current_turn`（L64-L68）：反向扫描会话事件取最近 turn/start 的回合号。
- `post_execute`（L70-L86）：结果 value 含 dict 型 ask 且 question 非空时，记录问题与字符串化选项，并返回 PostToolDecision(concludes_turn=True)。
- `on_turn_stopping`（L88-L149）：定位该 turn 最后一个 turn/start 之后的事件；tool/call 建 callId→(name,args) 映射（arguments 解析失败记空 dict）；tool/result 按 toolCallId 找名字并用 spans_from_observation 累积跨度；assistant/message 取同回合最后非空文本作为答案与其 seq；有答案时对跨度做 mark_quoted、rank_spans_for_answer(limit=12) 与 citations_from_spans(text_limit=500)，append citation/attached（含 turn/messageSeq/citations/observedSpans）；最后弹出并 append ask/request。

## 依赖与契约
- 依赖 bookfriend.evidence（citations_from_spans、mark_quoted、rank_spans_for_answer、spans_from_observation）、bookfriend.harness.session.Session、bookfriend.harness.tools.PostToolDecision。
- 事件契约：post_execute 从 result.value["ask"] 读取 question/options；写入的事件类型为 citation/attached 与 ask/request。
- Session 需提供 events 序列与 append(type, data) 接口。

## 风险与边界
- `_text_of` 对非 dict 内容直接返回空串，富内容（如多模态）会被忽略。
- 引号提取仅按正则启发式，嵌套或跨行引文不会被识别。
- ask_by_turn 以回合号为键，同一回合多次 ask 只保留最后一次。
