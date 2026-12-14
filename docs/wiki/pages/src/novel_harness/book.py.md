# src/novel_harness/book.py

- sha256: 22fe060441157cd6ba213af47bb137933f0292fffb624e7b8630f487d5bbcdb3
- category: code
- loc: 324
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

只读章节语料访问层：按 novel-splitter 产出的 `raw/manifest.json` 打开一本书，对外提供章节列表、原文读取、整书拼接、关键词/正则检索、按章检索与命中统计。类注释（L19）明确其只读属性。

## 关键实现

- 章节模型（L9-L16）：`Section` 冻结 dataclass，字段 `seq`（可为 None）、`kind`、`title`、`file`、`chars`。
- 构造与书名推断（L21-L47）：`name` 缺省时扫描 `data_root` 下含 `raw/manifest.json` 的目录，候选数不等于 1 即报“必须显式指定书名”（L34-L38）；缺 manifest 抛 `FileNotFoundError`（L45-L46）；标题缺省取 manifest 的 `book`（L48-L51）。
- 章节清单（L52-L62）：从 `manifest["sections"]` 构造 `Section`，无 `file` 的条目被过滤（L61），`chars` 强制转 int（L58）。
- 缓存（L63-L64）：`_line_cache` 按文件名缓存行列表，`_full_text` 缓存整书拼接结果。
- 章节访问（L66-L83）：`chapters()` 只保留 `kind == "chapter"`；`section(seq)` 线性查找，未命中抛 `KeyError`；`lines()` 首次读文件为 utf-8 并按行切分，文件缺失抛 `FileNotFoundError`。
- 整书拼接（L85-L92）：仅拼接 `chapters()`，用换行连接。
- 目录视图（L94-L118）：`describe` 接受 `start`/`limit`（均下限钳制为 1，L102-L107），返回书名、章节三元组、总数与 `truncated`（L117）。
- 检索（L120-L216）：按字符集 `\[](){}.*+?^$|` 判定是否正则（L126-L127）；非正则时按空白切词并用子串匹配。正则分支按文档序产出，截取命中前后 40/120 字符（L152-L153）；关键词分支打分：整串命中 +10，每个命中词 +2.0 再加重复次数×0.5（上限 5 次）（L170-L174），超 240 字符的行按锚点截 80/200 字符（L175-L183）；结果按 `(-score, chapter, line)` 排序（L194），每条附 `read_hint`（前后 20/40 行，L200-L205），`order` 标注 `document` 或 `relevance`（L215）。
- 按章检索（L218-L261）：正则匹配，`max_hits` 上限用满后仍继续累计 `total` 以保证 `truncated` 准确（L236-L237）。
- 统计（L263-L277）：逐章统计命中行数，仅返回命中非零的章节。
- 读取（L279-L324）：默认 `max_lines=1000`、`max_chars=200000`；`start` 越界返回 error（L291-L294）；`end` 受 `start + max_lines - 1` 与总行数双重钳制（L298）；行前缀 `f"{line_no:5d}\t"`（L303）计入字符预算，超预算时回退 `end` 并置 `stopped_by_chars`（L304-L307）；返回 `requested_end`、`total_lines` 与 `truncated`。

## 依赖与契约

- 仅依赖标准库 `json`、`re`、`dataclasses`、`pathlib`；数据契约来自 novel-splitter：目录形状为 `<data_root>/<book>/raw/manifest.json` 加各章文件，manifest 需含 `book` 与 `sections[]`（`seq`/`kind`/`title`/`file`/`chars`）。
- `Book` 实例被上层 Agent 的工具层调用，返回 dict 结构即为工具输出契约（键名如 `book`、`chapters`、`hits`、`text`、`truncated`、`read_hint`）。

## 风险与边界

- `_line_cache` 与 `_full_text` 无淘汰，整书检索会一次性驻留全部章节文本；`full_text()` 还会额外拼出一份全书字符串。
- 非正则检索是子串匹配、不切中文分词，长词无边界；打分只做两级 tie-break，同分行按文档序。
- `section(seq)` 遍历全部 `sections`（含非 chapter 类型），seq 为 None 的条目在检索中按 `int(seq or 0)` 归零，可能与真实 0 号冲突。
- manifest 的 `chars` 被直接信任，未与文件实际长度校验；错误只在使用时暴露。
- 检索错误（非法正则）以 `{"error": ...}` 返回而非抛出，调用方必须显式判断该键。
