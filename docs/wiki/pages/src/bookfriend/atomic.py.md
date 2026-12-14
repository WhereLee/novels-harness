# src/bookfriend/atomic.py
- sha256: ebca14f8904f813e43c9eed27b46d590c3c2b2493abd9b740ee486cc54ce94c5
- category: code
- loc: 29
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 提供 JSON 文件的原子写：先写同目录临时文件再 `os.replace` 覆盖目标。
- 保证读者看到的是完整旧文件或完整新文件，不出现半截内容。
- 在失败路径清理临时文件，避免残留。

## 关键实现
- `write_json_atomic`（L10-L29）：入参为 `path` 与任意 `payload`，先把入参统一转 `Path`（L11）。
- 建父目录（L12），用 `tempfile.mkstemp` 在同目录生成 `.名字.随机.tmp` 临时文件（L13-L17），保证与目标同文件系统以便原子替换。
- 写入分两步：`os.fdopen(fd, "w", encoding="utf-8", newline="")`（L19），`json.dumps(ensure_ascii=False, indent=2)` 后补一个换行（L20），再 `flush()` + `os.fsync()`（L21-L22）确保落盘。
- `os.replace(temp_name, path)`（L23）完成原子替换。
- 异常分支（L24-L29）：尽力 `os.unlink` 临时文件并吞掉 OSError（L25-L28），随后原样重抛。

## 依赖与契约
- 仅标准库 json/os/tempfile/pathlib，无项目内依赖。
- 格式契约：UTF-8 编码、两空格缩进、非 ASCII 字符不转义、文件末尾单个换行（L19-L20）。
- 调用方：`ingest.py` L11 导入并在 L351-L353、L394 写章节映射/角色/场景与旧书快照；`librarian.py` L29 使用。注意 `bookfriend/knowledge.py` L92 另有一份同名实现，`evaluation.py` L24 导入的是后者。

## 风险与边界
- 父目录创建失败或 `mkstemp` 失败时未进入清理分支，但因尚未产生临时文件，属可接受。
- `os.fsync` 只同步文件内容，未对父目录 fsync，断电场景下目录项持久性无保证。
- 临时文件名以目标名前缀，若进程崩溃会残留 `.名字.*.tmp` 文件，本模块不做启动清理。
- 与 `knowledge.py` 的同名函数重复实现，两处行为若分叉会导致写入格式不一致。
