# src/bookfriend/reader.py
- sha256: 6b858b410ca7ab9c0d74a31e21ec0a32f31feedacfaae0134c7555328671a585
- category: code
- loc: 207
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义按读者区分的阅读偏好档案 ReaderProfile，与其对应的加载、保存与增量修改逻辑。
- 类注释明确其与 BookProfile 分离：书档描述书是什么，读者档描述这个人想怎么读。
- 维护 readers/<reader_id>.json 的路径安全化，并支持从旧版 profile 覆盖数据迁移。

## 关键实现
- 工具函数：`_now`（L15-L16）UTC ISO 时间；`_clean`（L19-L20）折叠空白；`_note_matches`（L23-L26）相等或（长度>=4 时）双向包含匹配；`_remove_note`（L29-L33）匹配到即删除并返回新列表，否则 None。
- `reader_path`（L36-L38）：reader_id 经 `[^0-9A-Za-z_-]+` 替换为 '-' 并去首尾 '-'，空值回退 DEFAULT_READER_ID（"local"，L12），输出 book_root/readers/<id>.json。
- `ReaderProfile`（L41-L123）：字段 reader_id/book_id/preferences/boundaries/angles/notes/reading_progress/open_questions/version/updated_at；`__post_init__`（L60-L74）清洗字符串、去重列表、version 至少 1 且容错为 1、缺省填充 updated_at。
- `summary`（L87-L104）：按偏好/边界/想多聊/阅读进度/还惦记的问题/备注顺序拼中文摘要，超长按 max_chars 截断并以 "…" 结尾。
- `to_dict`（L106-L107）/`from_dict`（L109-L123）：asdict 输出；反序列化按白名单字段挑选，忽略未知键。
- `load_reader`（L126-L166）：优先读取既有 json，解析失败或类型错误时新建；存在 legacy_profile_path 时把 overlay 按 `；`/`;` 切分为 preferences，并迁移 boundaries/angles；无论如何都 save_reader 落盘。
- `save_reader`（L169-L172）：刷新 updated_at 后用 write_json_atomic 原子写入。
- `apply_reader_note`（L175-L207）：kind 为 boundary / angle / 其他（preferences）；action=="remove" 时用 _remove_note 删除，未命中返回 None；添加时重复项返回 None，否则追加；成功后 version 自增并刷新 updated_at。

## 依赖与契约
- 依赖 `.atomic.write_json_atomic` 与标准库 json/re/dataclasses/datetime/pathlib。
- 磁盘契约：readers/<safe reader_id>.json 与 ReaderProfile.to_dict 字段一一对应；旧版档案需含可选 overlay（分号分隔）、boundaries、angles。
- 返回约定：apply_reader_note 返回修改后的同一对象，无实际变更时返回 None；load_reader 一定会写回文件。

## 风险与边界
- 删除使用包含匹配（长度>=4 双向包含，L23-L26），可能误删相近但不同的条目。
- load_reader 即使文件损坏也会静默重建并覆盖保存，损坏内容不可恢复。
- summary 截断按字符数而非 token，超长摘要可能与 max_chars-1 的内容混合截断点。
