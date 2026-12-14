# src/bookfriend/ingest.py
- sha256: 534f7b8a1b9563668c7ddbe57b619abb00a3d0dffdede03d5d595d9e561950a9
- category: code
- loc: 480
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 把上传的书籍字节流解码为文本，切分为章节草稿，再落盘为 books 目录下的 raw 章节文件与 memory 导航文件。
- 提供三种入口：`ingest_bytes`（内存字节）、`ingest_file`（磁盘文件）、`replace_book_text`（原地替换既有书）。
- 负责编码探测、章节/片段切分、安全文件名生成，以及替换失败时的回滚。

## 关键实现
- `detect_encoding`（L31-L44）：BOM 优先（`utf-8-sig`/`utf-16`），否则依次尝试 utf-8、gb18030、utf-16，全失败回退 utf-8。
- `decode_text`（L47-L52）：按探测编码 `errors="replace"` 解码，去 BOM，统一换行符为 `\n`，返回 (文本, 编码名)。
- `_heading`（L55-L65）：行长 ≤100、非空、不以句末标点结尾，再依次匹配中文“第X章/回/节/卷/部/篇”、英文 Chapter/Part（含罗马数字）、Markdown `#` 标题；返回去 `#` 后的标题。
- `split_chapters`（L68-L119）：先收集所有标题行；标题 ≥2 时把首个标题前的内容包成“序”章，其余每个标题到下一个标题之间为正文，空正文跳过；不足 2 个标题则按累计 ~9000 字符切“片段 N”；完全无内容抛 `ValueError("文本为空，或没有可用内容")`。
- `_safe_filename`（L122-L124）：非法字符 `\/:*?"<>|` 与空白替换为下划线，截断 40 字符，前缀三位序号，空标题回退 `chapter`。
- `write_book`（L127-L159）：归一化换行后切章，`library.create_record` 建书目，失败时调用 `library.delete(record.id)` 清理半成品（吞 OSError）再抛。
- `_write_book_files`（L162-L231）：建 raw/memory 目录，逐章写 UTF-8 章节文件（末尾补换行），收集 `sections`（seq/kind/title/file/chars）与 `chapter_map`（seq/title/summary，summary 取空白折叠后前 160 字符）；写 `manifest.json`（book/author/source/encoding/created_at/sections），`chapter_map.json`，以及空数组的 `characters.json`、`scenes.json`；最后置 `status="ready"`、chapter_count、char_count、`corpus_fingerprint(raw, sections)` 并 `record.save()`。
- `_write_raw_bundle`（L234-L283）：与 `_write_book_files` 前半段逻辑重复，但只写 raw 目录且 manifest 的 book/author 留空，返回 (sections, chapter_map, total_chars)，供替换流程使用。
- `replace_book_text`（L286-L444）：在临时目录 `.raw-next-{token}` / `.memory-next-{token}` 暂存，计算新 fingerprint；仅当内容未变且 memory 已存在时 `preserve_memory`（L346-L348）不重置 chapter_map/characters/scenes；随后 rename 交换 raw 与 memory，内容变化时把 `profile_path` 与 `book_map.db` 改名备份，重置 `profile_version=0`，保存 book.json。异常时用替换前的 `old_book` 恢复字段与 book.json，并按 swap 标记回滚各备份；finally 清理临时目录，成功后才删除备份。
- `ingest_bytes` / `ingest_file`（L447-L480）：前者解码后转 `write_book`；后者读字节、标题缺省取 `path.stem`、source_file 取 `path.name`。

## 依赖与契约
- imports：`json`、`re`、`shutil`、`uuid`、`dataclasses`、`datetime`、`pathlib.Path`，以及 `.atomic.write_json_atomic`、`.library`（`BookRecord`、`Library`、`corpus_fingerprint`）。
- 对 `Library`/`BookRecord` 的契约：`create_record`、`delete`、`record.raw_root`、`record.memory_root`、`record.root`、`record.profile_path`、`record.book_json_path`、`record.to_dict()`、`record.save()`，字段 status/chapter_count/char_count/corpus_fingerprint/profile_version/title/author。
- 落盘产物契约：raw 下 `manifest.json` + 章节 txt；memory 下 `chapter_map.json`/`characters.json`/`scenes.json`；books 根下 `book_map.db`。
- 文档字符串声明：替换后 journal 保留旧 fingerprint 会被 Librarian 视为过期，wiki/priors 需调用方自行归档（L294-L303）。

## 风险与边界
- `split_chapters` 中 `_heading(line)` 被调用两次（L71-L73），大文本下重复正则开销明显。
- `_write_raw_bundle` 与 `_write_book_files` 存在大段重复实现，两处切片规则需同步维护，否则首次导入与替换行为不一致。
- `replace_book_text` 的交换用 rename 序列而非原子目录替换，进程在两次 rename 之间崩溃会留下 `.raw-old-*` 与缺失的 raw 目录；`shutil.rmtree(..., ignore_errors=True)` 会掩盖清理失败。
- 回滚中多处 `except OSError: pass`，备份留在磁盘上仅靠命名约定提示人工恢复，无日志。
- `preserve_memory` 依据 fingerprint 相等，若章节文件内容相同但 manifest 元数据（如 source）变化会被视为未变，chapter_map 不更新。
- `_safe_filename` 只截断 40 字符且不检测重名，理论上不同标题可映射到同一文件名（有三位序号前缀，实际冲突概率低）。
