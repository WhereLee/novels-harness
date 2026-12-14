# src/bookfriend/profile.py
- sha256: df4309535f3d527fda56e4ce9fea23d4b32bd383528bd12f80fb27f3d4bc80a1
- category: code
- loc: 549
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 维护“阅读档案”（BookProfile）：题材、叙事风格、人物、术语、主题、讨论边界、可聊角度与阅读提示；只作导航与风格，不作原文证据。
- 用 LLM 从章节样本生成档案（`build_profile`），解析失败或调用异常时退化为启发式抽取人物与术语。
- 提供档案读写（load/save）、摘要渲染与 agent 驱动的增删笔记（`apply_profile_note`）。

## 关键实现
- `BookProfile`（L19-L104）：dataclass 字段全集；`summary`（L41-L82）逐行拼题材/风格/人物/术语/主题，边界在 include_reader_notes 时输出且过滤含“剧透/凶手/结局/反转/死亡”等词的条目；超 max_chars 截断加省略号。
- `from_dict`（L87-L104）：白名单字段过滤后构造，忽略未知键。
- `load_profile`（L107-L116）：文件缺失、读失败、JSON 错或非 dict 均返回 None。
- `_next_profile`（L119-L124）：复制字典、应用变更、version+1 并清空 updated_at 以重新生成时间。
- `_note_matches`/`_remove_note`（L127-L137）：相等或（note ≥4 字时）互相包含即匹配，移除首个匹配项，未命中返回 None。
- `apply_profile_note`（L140-L188）：action=remove 时按 kind 从 boundaries/angles/overlay（按分号拆分）移除；add 时 boundary/angle 去重追加；其余 kind 视作提示，重复（子串）则返回 None，否则以“；”拼接追加到 overlay。
- `save_profile`（L191-L192）：调用 `.atomic.write_json_atomic` 原子落盘。
- `_PROFILE_PROMPT`（L195-L216）：生成提示词，明确不写完整梗概、不生成防剧透边界、只输出一个 JSON 对象及字段说明。
- `_sample_text`（L219-L264）：环境变量控制样本字符数（默认 40000）、每章行数（60）、章节数（24，可被 override 覆盖）；章节多于上限时按步长等距抽样；按 include_seq 决定 `[seq=N]` 标签；最后整体截断到 max_chars。
- `_parse_json`（L267-L276）：取首尾花括号间的 JSON，失败返回 None 而非抛错。
- `_strings`（L279-L287）与 `_cast`（L290-L307）：字符串列表去重限长，人物条目要求 name 非空并保留 role/aliases。
- 启发式资源（L310-L408）：`_CJK_RE` 全汉字正则、`_SURNAMES` 常见姓氏集合、`_NAME_CUES` 动词/介词提示词、`_TERM_STOP` 虚词停用表。
- `_heuristic_cast`（L411-L435）：遍历样本，命中姓氏后取 2/3/4 字全汉名，且后接提示词才计数；两字名需出现 ≥2 次，包含已有名字的候选跳过，最多 8 个。
- `_heuristic_terms`（L438-L459）：2-4 字全汉 n-gram 计数，出现 <2 次、停用词、人名或包含已选词者跳过，最多 8 个。
- `_fill_heuristic_profile`（L462-L482）：仅当 cast/terms 为空时填充，置信度降为 low，并追加“启发式抽取只作导航”的边界说明。
- `build_profile`（L485-L549）：sample 缺省时采样；空样本直接返回低置信 fallback；调 `client.chat`（temperature 0.2，stream 时传空 on_delta，支持 extra_body），成功后 usage.add；JSON 解析失败或调用异常均走启发式回填；成功路径逐字段构造 BookProfile（terms/themes/boundaries/angles 限 40 条）并再跑一次启发式补空。

## 依赖与契约
- imports：`novel_harness.book.Book`、`.harness.llm.compat.ChatClient`、`.atomic.write_json_atomic`、`.usage.Usage`。
- ChatClient 契约：`chat(messages, temperature=..., extra_body=..., on_delta=...)` 返回含 content 的响应，可由 `usage.add` 记账。
- 环境变量契约：BOOKFRIEND_PROFILE_SAMPLE_CHARS、BOOKFRIEND_PROFILE_LINES_PER_CHAPTER、BOOKFRIEND_PROFILE_MAX_CHAPTERS。
- 生成的 JSON 字段（genre/narrative_style/cast/terms/themes/boundaries/angles/overlay/confidence）即档案持久化结构；`book_map.py` 复用 `_sample_text`。

## 风险与边界
- `summary` 的剧透词过滤（L65-L72）是关键词硬编码，换说法的剧透边界不会被过滤。
- `apply_profile_note` 的包含匹配（≥4 字）可能误删/误判相似条目；overlay 以分号作分隔符，笔记正文含分号会被再次拆分。
- 启发式 n-gram 抽取对长样本是 O(n) 但常数较大（2-4 字滑窗），大样本下有 CPU 开销；抽取质量低，代码明确用 confidence=low 标注。
- `build_profile` 捕获所有异常走启发式回填（L531-L533），模型/网络错误被静默降级，调用方无法区分。
- `_sample_text` 等距抽样只取每章开头若干行，中后段情节不在样本内，档案与建图结论可能偏前段。
