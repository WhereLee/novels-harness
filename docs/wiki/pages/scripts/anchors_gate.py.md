# scripts/anchors_gate.py

- sha256: 2bab03a3896a200a3806e11800bca8e28b57f7cdbee186b7aa4642843bf26fb0
- category: code
- loc: 390
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

只依赖标准库的门禁脚本，同时承担两个模式：默认模式校验 `docs/CONFORMANCE_ANCHORS_20261213.md` 的锚点表结构与冻结文档哈希（G0-A），`--statement` 模式先跑同一套完整性校验，再由 F/V 锚点现状列生成完成声明（G0-E），避免"先删行再宣布闭合"。输入为锚点文档、ADR 文档与 git HEAD blob；输出为 stdout 计数与 `GATE PASS`/`STATUS: CLOSED`，退出码 0 通过、1 失败。

## 关键实现

- `parse_anchors`（L81-L130）：逐行取以 `|` 开头的行，首格须匹配 `ID_RE`（L51）；按前缀取期望列数 `COLS`={F:6,V:5,E:4}（L52），校验空单元格；F/V 行的现状列（F 第 4 列、V 第 3 列）按 `[·/、]` 切词（L54）并要求每个 token 属于 `STATUS_ALLOWED`（L53），其后一列必须 `fullmatch E[123]`（L55）。
- `check_stages`（L133-L150）：F/V/E 的阶段列索引由 `STAGE_COL`（L58）给出，单元格须命中 `STAGE_RE`（G0-G3/H1-H5/L1，L59）或含"回归/全程"（L60）。
- `check_sets`（L153-L168）：实际 ID 集合必须与硬编码 `EXPECTED`（L69）完全一致，期望值为 F 26 个、V 16 个、E 15 个共 57 个；未知 ID、缺失 ID、总数不符均报错。
- `resolve_statement_ids`（L181-L210）：无 `--ids` 时默认选中全部 F/V 行；显式列表拒绝 E 前缀（"E 行无现状列"）与非 `EXPECTED` 内的 ID，结果按锚点清单出现顺序排序。
- `is_closed`（L175-L178）与 `run_statement`（L213-L234）：现状列切词后全部为"已闭合"才算闭合；打印生成日期、selected/closed/open 计数、未闭合明细，全部闭合才输出 `STATUS: CLOSED` 并返回 0。
- `parse_frozen_hash`（L237-L263）：截取 `## V2-D05` 标题到下个 `## ` 之间区块，抽取 64 位小写 SHA-256，多于一个即失败（无法唯一确定）。
- `compute_blob_hash`（L266-L282）：执行 `git cat-file blob HEAD:<rel>` 对 stdout 原始字节做 SHA-256，使比较口径为提交内容（LF）而非工作区文件。
- `main`（L285-L386）：先对 stdout/stderr `reconfigure(encoding="utf-8")`（L286-L290）保证中文诊断可读；`--ids` 不带 `--statement` 直接 `parser.error`（L315-L316）；两条路径均先跑 `parse_anchors`+`check_sets`+`check_stages`+冻结哈希比对（L337-L345、L359-L369），errors 非空即 `STATEMENT FAIL`/`GATE FAIL` 并返回 1。

## 依赖与契约

外部命令 `git cat-file blob`（L270-L274）依赖仓库已提交 HEAD；工作目录由 `--root` 指定，默认取脚本父目录的父目录（L291-L293）。默认读取 `<root>/docs/CONFORMANCE_ANCHORS_20261213.md`、`<root>/docs/DECISIONS.md`、`<root>/docs/ARCHITECTURE_foundation.md`（L319-L321），三者均可用 `--anchors`/`--decisions` 覆盖。冻结文档必须位于 `--root` 内，否则直接失败（L323-L325、L354-L357）。脚本自身不写文件。

## 风险与边界

- 锚点集合与列数、E 证据取值是硬编码常量（L51-L69），文档增删锚点必须同步改脚本，否则必失败。
- 冻结哈希比较依赖 `git` 可执行与 HEAD 存在；`git cat-file` 非零退出被记为错误而非异常抛出（L278-L281）。工作区未提交改动不会进入比较，这是设计意图但也意味着本地修改不被拦截。
- 行内容以 `|` 手动切分（L72-L78），单元格内含未转义竖线会导致列数错乱；同一 ID 第二次出现被记为重复并丢弃（L98-L100）。
