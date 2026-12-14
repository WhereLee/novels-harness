# src/bookfriend/library.py
- sha256: 547352528426b5d29ec3f8b202967bb8462469c3ae50e105d6b26918118bdc10
- category: code
- loc: 216
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 实现书库 Library 与书籍元数据 BookRecord：创建、读取、列举、删除书目录，元数据落在每本书的 book.json。
- 提供 slugify / new_id 生成唯一书 id，并维护语料指纹 corpus_fingerprint 支持变更检测。
- 为 BookRecord 绑定根目录并派生 raw / memory / knowledge / sessions / profile 等路径。

## 关键实现
- `slugify`（L18-L20）：非法字符（保留 ASCII 字母数字与 CJK）替换为 '-'，去首尾 '-' 并转小写，截 48 字符，空则用 fallback。
- `BookRecord`（L27-L114）：字段 id/title/author/status/error/source_file/encoding/chapter_count/char_count/created_at/updated_at/profile_version/reader_version/corpus_fingerprint；`bind`（L48-L50）绑定 _root；路径属性 root/raw_root/memory_root/knowledge_root/profile_path/sessions_dir/book_json_path（L44-L74）；`book()`（L76-L77）构造 novel_harness.book.Book；`save`（L79-L82）刷新 updated_at 并 write_json_atomic；`to_dict`（L84-L87）去掉 _root；`from_dict`（L89-L114）按白名单字段构造并绑定根目录。
- `corpus_fingerprint`（L117-L132）：对每个章节的 seq、file 与文件字节（缺失记 "<missing>"）做 sha256，分隔符 0x1f/0x1e，取前 32 位十六进制。
- `Library.__init__`（L136-L138）：确保根目录存在；`new_id`（L140-L148）：slug-UTC 秒级时间戳，冲突时追加递增后缀。
- `create_record`（L150-L170）：mkdir(exist_ok=False) 建书目录，标题空时用"未命名"，状态初始 "processing"，保存 book.json。
- `get`（L172-L198）：book.json 缺失/损坏返回 None；读到记录后若 corpus_fingerprint 为空，尝试从 raw/manifest.json 的 sections 计算并回写保存。
- `list`（L200-L207）：glob */book.json 收集记录，按 updated_at 倒序；`delete`（L209-L216）：目录存在才 rmtree 并返回 True。

## 依赖与契约
- 依赖 `novel_harness.book.Book` 与 `.atomic.write_json_atomic`。
- 磁盘契约：每本书目录含 book.json，可选 raw/manifest.json（sections 为 [{seq, file}]）与 profile.json；记录字段名与 BookRecord 属性一一对应。
- corpus_fingerprint 为 32 位十六进制字符串，随 manifest 与章节内容变化。

## 风险与边界
- delete 直接 shutil.rmtree，无二次确认，非目录返回 False 但异常仍会向上传播。
- get 在指纹缺失时会写回 book.json，读取操作带副作用；并发读取可能竞争写入。
- 章节文件缺失被折叠进指纹为 "<missing>"，文件恢复后指纹会变化，需调用方接受重建语义。
