# scripts/audit_evidence.py

- sha256: 3a448c17adff63172eb05c1aa52567d506595b9ed3a2148be0d2ccd6ceb60f64
- category: code
- loc: 262
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

G1 证据审计脚本：扫描 `docs/dsh-wiki/` 与 `docs/harness-v1/` 下全部 Markdown，校验 `**Evidence**` 引用块（路径存在、行号区间在文件内、围栏片段首末实质行落在区间内），并要求每个证据页至少有一条引用；同时解析 `docs/harness-v1/V1-*-evidence.json` 的 `wiki_evidence` 字段。输出 `checked/missing_path/bad_range/snippet_miss/page_without_evidence` 计数与明细，任一类非空返回 1，DSH 根缺失返回 2（L226-L228）。

## 关键实现

- 正则契约（L32-L39）：`EVIDENCE_RE` 匹配 `**Evidence** — \`path:start[-end]\``；`TABLE_RE` 匹配 `| \`path\` | start-end |` 表格引用；`INLINE_RE` 匹配叙述内联引用；`FENCE_RE` 抓取其后的首个 ``` 围栏。
- `Audit` 数据类（L58-L103）：`_files()` 惰性遍历 dsh 与当前仓库构建索引；`target()` 对以 `DSH_PREFIXES`（L40-L48）开头的相对路径优先落到 DSH 根，否则落到仓库根，直接命中失败时按路径后缀唯一匹配；`check_range()` 越界（start<1、end<start、end>行数）记 `bad_range` 并返回 None，命中则 `checked+=1` 并返回切片。
- `audit_page`（L118-L176）：无任何引用且页名不在 `EXEMPT_PAGES`（L49-L55）时记 `page_without_evidence`；对每条证据取区间到下一处证据之间的文本找围栏，缺失或无可比对行记 `snippet_miss`；严格页要求首末实质行都在区间内，非严格页只要任一实质行命中即可（L156-L169）；表格引用只做区间校验不要求片段（L170-L174），内联引用仅计数不作审计（L175-L176）。
- `_strict_page`（L179-L191）：`docs/dsh-wiki/` 下的页面不严格；文件名含 `V1-N` 且 N>=4 的页面才启用首末行严格比对，V1-01..03 与旧 wiki 按原契约审。
- `substantive`/`normalize`（L106-L115）：按空白归一后长度 >= 8 的行才算有意义探针，避免用 `}` 之类的行蒙混通过。
- `audit_evidence_json`（L198-L216）：对每个 JSON 记录取 `wiki_evidence` 字符串，非字符串或不可解析记入 `missing_path`，可解析则走同一 `check_range`。
- `main`（L219-L258）：`--dsh` 缺省取环境变量 `DSH_PATH`，再缺省为硬编码的 `C:\Users\lrs\Desktop\btxt\dsh-src`（L224）；只遍历两个目录的 `rglob("*.md")` 并按路径排序。

## 依赖与契约

读取 DSH 源码树（外部路径，经 `DSH_PATH` 或 `--dsh` 指定）与当前仓库根（由 `Path(__file__).parents[1]` 推出，L223）；读取 `docs/harness-v1/V1-*-evidence.json`。无写操作，无子进程调用，仅标准库。退出码：0 全通过、1 有任意一类问题、2 DSH 根不存在。

## 风险与边界

- DSH 根与仓库根都会 `rglob("*")` 全量建索引（L72-L76），大仓下为一次性的 O(文件数) 开销，且对每个后缀候选要求唯一匹配，重名路径会退化为直连路径并可能误报 `missing_path`。
- 默认 DSH 路径是硬编码的 Windows 本机路径（L224），在无该目录的机器上脚本直接退出 2，不会进入内容审计。
- 非严格页（旧 wiki 与 V1-01..03）只要求"任一实质行命中"，引用了错误但相近的行号也可能通过；`page_without_evidence` 仅对非豁免页判定，豁免名单硬编码（L49-L55）。
