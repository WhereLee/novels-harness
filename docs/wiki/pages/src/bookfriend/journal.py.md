# src/bookfriend/journal.py
- sha256: 284bd51519ba9cd6459a0cbcf47b92f012ab3b27209babce00f032a51913c75a
- category: code
- loc: 404
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 维护 `journal.jsonl` 追加式问答日志：每条记录一次对话轮次的问题摘要、答案节选、状态、错误、工具名与引用。
- 对写入字段做长度与数量裁剪（问题 2000 字、答案 500 字、错误 300 字、引用 12 条等），并按规则规范化引用。
- 提供缓存读取、按 session 过滤、游标增量、按 session 删除（原子重写）、引用锚点摘要与按问题聚合锚点。

## 关键实现
- 常量（L12-L18）：`MAX_QUESTION_CHARS=2000`、`MAX_ANSWER_CHARS=500`、`MAX_ERROR_CHARS=300`、`MAX_CITATIONS=12`、`MAX_CITATION_TITLE_CHARS=120`、`MAX_CITATION_TEXT_CHARS=160`、`MAX_TOOL_NAMES=20`。
- 全局注册表（L20-L57）：按规范化路径（`os.path.normcase(resolve())`）维护锁、已见 id 集合、条目缓存、已加载集合与 `(size, mtime_ns)` 时间戳；`_states` 在 `_REGISTRY_LOCK` 下返回共享对象，多个实例共用同一份缓存。
- `_clip`（L32-L36）：先按空白折叠，超长截断并以 `…` 结尾（保留 limit-1 字符 + 1 个省略号）。
- `_normalize_citations`（L60-L102）：丢弃非 dict、chapter/line 非法或 ≤0 的项；按 (chapter, line) 去重，同键时 quoted 覆盖非 quoted；排序键为先 quoted、再 read、再章节与行号，最后截取 12 条（注释说明引文是真实证据需优先保留）。
- `_normalize_tools`（L105-L120）：单字符串包成列表，去空去重，上限 20。
- `JournalEntry`（L123-L181）：`__post_init__` 做 id 兜底（`{session_id}:{turn}`）、字段 strip、问题/答案/错误裁剪，`answer_chars` 缺省取原始答案长度，`answer_truncated` 在原始长度超过 500 时置真；`to_dict` 用 `dataclasses.asdict`，`from_dict` 用宽松类型转换（非法 tool_names/citations 退化为空列表）。
- `_stamp_unlocked` / `_read_unlocked`（L198-L229）：stamp 为 (size, mtime_ns)；读取时损坏行与不可解析记录静默跳过（L216-L228），`errors="replace"` 保证不因坏字节中断。
- `_cached_unlocked`（L231-L241）：stamp 变化或未加载时整体重读，重建 entries 与 seen；注释说明外部进程可能重写文件。
- `_ensure_trailing_newline`（L243-L251）：文件末尾缺换行时补一个，避免下一条记录粘在残行后。
- `append`（L253-L268）：持锁，id 已存在返回 False；建目录、补换行、追加一行 JSON 并 fsync；成功后更新 seen、缓存与 stamp。
- `entries`（L270-L275）：返回缓存副本，可按 session 过滤；`since`（L277-L285）按游标 id 返回其后条目，找不到游标则返回全部。
- `delete_session`（L287-L329）：保留其它 session 的条目；全被删则直接 unlink 并清缓存；否则用 `tempfile.mkstemp` 写临时文件、fsync、`os.replace` 原子替换，失败时删除临时文件并抛出。
- `_anchor_line`（L331-L339）：生成 `- 第 N 章 第 M 行：<48 字标签>` 的中文锚点行。
- `digest`（L341-L373）：倒序遍历该 session 的条目，跳过 cancelled/error；给定 `corpus_fingerprint` 时要求条目指纹（或 fallback）一致；按 (chapter,line) 去重收集锚点，达到 limit 即返回。
- `anchors_by_question`（L375-L404）：正序遍历，按问题聚合锚点（每条最多 max_per_entry），跳过空问题与无锚点问题。

## 依赖与契约
- imports：`json`、`os`、`tempfile`、`threading`、`dataclasses`（asdict/dataclass/field）、`datetime`、`pathlib.Path`、`typing.Any`，无包内依赖。
- 文件格式契约：每行一个 `JournalEntry.to_dict()` JSON，字段名与 dataclass 一致（id/book_id/session_id/turn/status/question/answer_excerpt/error/tool_names/citations/created_at/corpus_fingerprint/answer_chars/answer_truncated）。
- 引用契约：citations 项含 chapter/line/title/text/kind（quoted|read|observed）/quote_hash，kind 排序影响保留优先级。
- 消费方契约：`entries()` 被 `knowledge_db` 等模块读取以构建只读视图；`digest`/`anchors_by_question` 输出中文锚点行供提示词使用。

## 风险与边界
- 锁与缓存是进程级的共享 dict，`_PATH_LOADED`/`_PATH_STAMPS` 等返回的是全局引用（L57），跨实例共享导致同类多实例之间的 stamp 相互影响，属于隐式全局状态。
- `_read_unlocked` 静默跳过损坏行，若文件被外部半写会丢掉整行而不报警，且 `answer_chars` 等由文件内容决定，无法与源真值核对。
- stamp 仅 (size, mtime_ns)：若外部进程改写后大小与 mtime 完全相同（极端），缓存不会失效。
- `_ensure_trailing_newline` 在 `append` 持锁内做两次文件打开，与其他进程并发追加时仍可能交错写入（文档声明仅单进程写者安全）。
- `delete_session` 的全删分支 `unlink` 后没有 fsync 目录，崩溃语义弱于标准原子替换。
- `digest`/`anchors_by_question` 在 `corpus_fingerprint` 为空时不做过期过滤，条目是否为旧书内容取决于调用方是否传入指纹。
