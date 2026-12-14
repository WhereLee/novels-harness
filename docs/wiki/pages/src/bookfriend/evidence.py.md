# src/bookfriend/evidence.py
- sha256: 0f930b88727fb10bb2ee068f6b95bc1cb890b05a747333b1bdd5b542419c095e
- category: code
- loc: 379
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义"证据片段"（`EvidenceSpan`）模型：记录一轮对话中由 `read_chapter`/`search_text` 观察到的原文范围。
- 从工具轨迹中抽取证据片段，并把最终答案实际引用的段落标记为 `quoted`（缩窄到被引用的具体行）。
- 按与最终答案的重叠度为片段排序，并输出引用字典（供 journal 的 citations 使用）。

## 关键实现
- `_QUOTE_MARKS` / `normalize_quote`（L8-L18）：删除全部空白并把中英文引号、方括号引号从文本中移除，作为包含匹配前的一步归一化。
- `quote_hash`（L21-L22）：对归一化文本取 sha1 前 16 位十六进制，作为引用指纹。
- `EvidenceSpan`（L25-L58）：chapter/start/end/text/kind（默认 observed，另有 read/search/quoted/external）/title；`key()` 为 `chapter:start-end:hash`；`to_citation` 输出 chapter/title/line(=start)/end/text/kind/quote_hash，并在给定 text_limit 时截断加省略号。
- `spans_from_observation`（L68-L124）：仅处理 dict observation。`read_chapter` 时章节取 args，start 优先 observation.start（回退 args.start，最小 1），text 非空才算，end 取 max(start, observation.end)，生成 kind="read"；`search_text` 时遍历 hits，要求 chapter/line/text 均有效，生成 kind="search"（start=end=line）。其他工具返回空。
- `spans_from_tool_trace`（L127-L139）：逐项调用上函数，跳过非 dict 项与非法 args。
- `_number_and_body`（L142-L146）：把 `行号\t正文` 形式的行拆成 (行号, 正文)，否则返回 (None, 原行)。
- `_quoted_line_spans`（L149-L213）：只处理 kind=="read" 的片段；把文本按行拆出带行号的条目，用严格归一化文本与 `_content_chars` 宽松文本分别做包含匹配，在最多 40 行窗口内寻找最短命中区间（同长度取更早起点），超过 `len(quote)+120` 字符即停止扩张；命中后产出 start/end 锚定到真实行号、text 为该区间原文、kind="quoted" 的新片段，同区间去重。
- `mark_quoted`（L216-L265）：先把引文归一化；用 `……`/`…`/`...` 把引文切成 ≥8 字符的片段（否则保留整段），对每个 span 依次尝试行级定位，去重合并；若 span 无条件文本包含则整体标记为 quoted；否则原样保留。没有有效引文时直接返回原列表。
- `_content_chars`（L268-L274）：仅保留字母数字与 CJK 统一表意文字，作为廉价重叠度量；`normalize_quote_loose`（L277-L284）即其公开别名（注释说明模型常把逗号改句号，不应因此判为未验证引文）。
- `_gram_set` / `_answer_overlap`（L287-L319）：按 4/3/2 字符 n-gram 交集数量加权（权重等于 n）求和；标题内容出现在答案中加 30；标题含“第 N 章”且答案出现“第N章/第0N章”加 20。
- `rank_spans_for_answer`（L322-L354）：答案内容为空时按原顺序取前 limit；否则排序键为 (是否为 quoted, -重叠分, 原始索引)，quoted 恒排最前，同分保持稳定顺序。
- `citations_from_spans`（L357-L379）：按 `span.key()` 去重；quoted 片段额外按 (chapter, start) 去重（同一行只保留一条引文）；达到 limit 即停止。

## 依赖与契约
- imports：`hashlib`、`re`、`dataclasses`（dataclass/replace）、`typing`（Any/Iterable），无包内依赖。
- 输入契约：工具名必须为 `read_chapter` 或 `search_text`；observation 结构分别为 `{start,end,text,title}` 与 `{hits:[{chapter,line,text,title}]}`。
- 输出契约：`to_citation` 的键（chapter/title/line/end/text/kind/quote_hash）与 `journal._normalize_citations` 读取的字段一致（chapter/line/title/text/kind/quote_hash），journal 侧会丢弃 end。
- 行号格式契约：read_chapter 文本的每行需以“数字 + 制表符”开头才能做行级引文定位，否则 `_quoted_line_spans` 返回空、只能整体判定。

## 风险与边界
- `mark_quoted` 中 `quote_parts` 对每个片段都调用两次 `normalize_quote(part)`（L229-L233 的过滤与条件），重复计算但无副作用。
- `_quoted_line_spans` 是 O(引文数 × 行数 × 40) 的窗口扫描，长 read 片段与多条引文时开销较大；`len(combined) > len(quote)+120` 的提前退出可能漏掉跨长段的真实引用。
- 宽松匹配（`_content_chars` 包含）会把仅字符序列相同、标点与空格完全不同的文本判为引文，存在误判可能。
- `citations_from_spans` 对 quoted 按行去重会丢弃同一行的不同区间，若同一行被引用两次只保留第一条。
- `_answer_overlap` 的分数是启发式权重，阈值与权重无源码依据可调，仅能反映实现意图。
- `spans_from_observation` 中 read 的 end 取 `max(start, observation.end)`，若 observation 未提供 end 则退化为 start，片段长度为 0 的语义未额外校验。
