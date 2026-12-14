# tests/test_app_v1_10b_citations.py
- sha256: 24df4f7827e2f0de3b9345e417210a99a7298a3a1953bdb56a18ff1bb77cdd3e
- category: test
- loc: 88
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖中文引号摘句函数 quoted_texts 的提取与短句过滤。
- 覆盖 TurnCitationsPolicy 在轮次结束时把观察到的工具结果与回答引文写为 citation/attached 事件。
- 覆盖追问（ask）在 post_execute 判定结束轮次并落 ask/request 事件。

## 关键实现
- 常量（L9-L16）：ANSWER 含一对中文引号；OBSERVATION 为 read_chapter 返回的章节片段字典。
- `make_session`/`assistant`（L19-L32）：构造固定 created_at 会话；助手消息同时带 content 与 stream 两条文本。
- `test_quoted_texts_extracts_chinese_quotes`（L35-L37）：长引文被提取为列表；仅单字的引文"引"因长度不足返回空列表。
- `test_turn_policy_attaches_citations_and_ask`（L40-L88）：依次追加 turn/start(turn_id=t1)、tool/call(read_chapter, 参数 chapter 1/start 1/end 3)、tool/result（内容为 OBSERVATION 的 JSON）、assistant/message，再调用 on_turn_stopping(session,1)；断言恰好一条 citation/attached，其 data 中 turn=1、messageSeq 等于助手消息 seq、observedSpans>=1、citations 非空且含 kind="quoted" 的条目（L71-L78）。
- 同用例 L80-L88：第二轮 turn/start 后以 post_execute 返回 value.ask 触发决策，断言 decision.concludes_turn 为 True，on_turn_stopping 后 ask/request 事件数据与输入问题、选项完全相等。

## 依赖与契约
- 被测模块：bookfriend.app.citations 的 TurnCitationsPolicy 与 quoted_texts；会话类型来自 bookfriend.harness 的 Session/SessionHeader。
- 事件契约：citation/attached 的 data 字段（turn/messageSeq/observedSpans/citations）、ask/request 的 data 为 question+options。
- 工具结果以 JSON 文本承载章节观察，policy 依赖该结构解析。

## 风险与边界
- 断言绑定中文引号提取规则与"两字不算引文"的阈值，阈值调整即失败。
- post_execute 以 SimpleNamespace 桩出 ctx 与结果对象，依赖 .value.ask 访问路径。
- 未覆盖无引文、多引文去重、工具结果非 JSON 等异常分支。
