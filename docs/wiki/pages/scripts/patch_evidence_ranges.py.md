# scripts/patch_evidence_ranges.py

- sha256: 3f8718691895e68723dba120dc396cdf7ade6c432ca9aaf50597a4cc1c0cd3f8
- category: code
- loc: 118
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

文档维护工具：扫描 `docs/dsh-wiki/**/*.md` 里 `**Evidence** ... `path:start-end`` 形式的引用，用紧随其后的代码块首/末"实质行"在目标文件中重新定位，把行号区间扩大到包住它们（只放宽、不收窄），并原地回写 md（L2-L7 docstring）。运行 `python scripts/patch_evidence_ranges.py`，始终返回 0（L114）。

## 关键实现

- 正则（L15-L26）：`EVIDENCE_RE` 抓 Evidence 行内反引号路径与 `start(-end)`；`FENCE_RE` 抓匹配点到下一处 Evidence 之间第一个 ``` 代码块；`DSH_PREFIXES` 决定路径根；`BAD_LINE` 过滤纯括号行与注释行。
- `substantive`（L33-L39）：代码块逐行 `normalize`（空白折叠为单空格），保留长度 ≥8 且非 BAD_LINE 的行作为探针，首尾两个探针用于定位。
- `locate`（L42-L55）：在目标文件全部行中找包含探针的行，落在 `[start,end]` 内取距离 0，否则取距区间最近者；最优距离超过 300 行返回 None（视为找不到）。
- `main`（L58-L114）：根为仓库根，`dsh = root.parent/"dsh-src"`；遍历 dsh-wiki 下所有 md；每条 Evidence 的路径前缀命中 `DSH_PREFIXES` 时基于 dsh-src，否则基于仓库根（L73-L74）；文件缺失、无代码块、探针找不到分别记入 `unresolved` 并跳过（L76-L94）。
- 区间改写（L96-L110）：`new_start=min(start,first)`、`new_end=max(end,last)`，未变化跳过；单行引用同时尝试 `path:start-` 与 `path:start` 两种替换（L101-L104）；按 `reversed(replacements)` 从后往前拼接，避免偏移错位（L107-L110）。
- 汇总（L111-L114）：打印 `changed=N unresolved=M`，并列出至多 40 条 unresolved，固定返回 0。

## 依赖与契约

读并原地改写 `docs/dsh-wiki`（无备份、无 diff 输出），只读引用同级的 `../dsh-src` 目录下文件；无外部命令、无环境变量。被改写对象是文档而非源码；`docs/` 不在 wiki 校验范围内（wiki_validate 排除 docs）。

## 风险与边界

- 原地改写且无备份：探针是子串匹配，同文件常见行可能命中错误位置，把区间放宽到无意义的范围。
- 存在 unresolved 时退出码仍为 0（L111-L114），调用方无法从退出码感知未解析项。
- 300 行距离阈值与"只放宽"是固定假设，上游大改后区间可能被放大到跨函数，只保证包含首末探针行。
- 仅处理每个 Evidence 后的第一个代码块；引用位与代码块之间插入其它内容或存在多个代码块时定位依据可能不符预期。
