# src/bookfriend/probe_judge.py
- sha256: cfb30736e210722eb213d63eff74783c4dd8589fc0aeb4a332946284b30484aa
- category: code
- loc: 95
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 用 LLM 作为评测员，对知识探针（ProbeCase）的回答按评分标准判定是否合格。
- 解析评测员输出的 JSON（容忍代码围栏），返回通过标志、原因与用量统计。
- 评测调用或解析失败时按“未通过”处理，保证评测流程不抛异常。

## 关键实现
- `_SYSTEM_PROMPT`（L8-L16）：要求只看回答是否满足评分标准、事实错误/错误归因/自相矛盾/回避问题判 false，只输出 `{"passed": true, "reason": ""}`。
- `_parse_json`（L19-L35）：去空白；若以 ``` 开头则剥离首行围栏与尾部围栏；截取首个 `{` 到最后一个 `}` 之间的文本解析；无 JSON 或非对象抛 ValueError。
- `ProbeJudge.__init__`（L39-L41）：保存 client 与 max_tokens（最小 200，默认 1200）。
- `judge`（L43-L95）：从 probe.expect["judge"] 取评分标准，缺失时直接返回 (True, "", {})（视为无标准即通过）；把问题、标准与截断到 12000 字符的回答拼成 user 消息，temperature=0.0；chat 异常返回 False 与截断 300 字的失败原因、llm_calls=1；成功时从 response 读取 prompt/completion/cached tokens；解析失败返回 False 与原因；passed 支持 bool 或字符串 "true"/"1"/"yes"；reason 截断 300 字。

## 依赖与契约
- 依赖 `.knowledge.ProbeCase`（question 与 expect 字段）。
- client 契约：需提供 chat(messages, temperature=..., max_tokens=...) 返回带 prompt_tokens/completion_tokens/cached_tokens/content 的响应对象。
- 返回契约为 (passed: bool, reason: str, usage: dict) 三元组。

## 风险与边界
- 无评分标准时静默判通过，可能掩盖漏配标准的用例。
- response 字段若为 None 会因 `int(None or 0)` 之外直接属性访问而抛 AttributeError（未捕获，在 try 之外）。
- 回答被硬截断至 12000 字符，长回答的关键部分可能未参与判定。
