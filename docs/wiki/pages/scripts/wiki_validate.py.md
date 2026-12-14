# scripts/wiki_validate.py

- sha256: d265524d50296bdb9ece191ec9cda9a15fb9eaec93ce7d7ccf40a3aed18ef179
- category: code
- loc: 178
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

Repo wiki 覆盖校验器：把版本库树（`git ls-files`）与 `docs/wiki/manifest.csv`、`docs/wiki/pages/**` 三方对账。`--rebuild` 按规则重建清单（防止清单本身漏项）；默认校验每个清单文件的页面存在、页面内嵌 sha256 与源文件一致、必备章节齐全、无占位符；任何缺口以非零退出报告。

## 关键实现

- 范围口径（L29-L46）：`EXT` 定义纳入的扩展名集合（.py/.java/.ts/.tsx/.sh/.yml/.sql 等），`SPECIAL` 收录 Dockerfile、`.gitignore`、`.env.example`、`.prettierrc`、`.gitleaks.toml`；`EXCLUDES` 按类别排除 docs/data/dist/依赖锁/二进制/robots/.md/repo-meta，排除项计数打印（L116-L121），防止范围缩水。
- `classify`（L61-L78）：先判排除再判类别；`tests/` 或 `/src/test/` 归 `test`，配置类扩展名与 SPECIAL 归 `config`，其余 `code`；未识别返回 None 计入 unclassified。
- `rebuild`（L89-L122）：对每文件算 sha256 与行数（L104-L105），按 `path,sha256,loc,category,page,status` 六列写 CSV（L110-L114）。
- `validate`（L125-L163）：逐行核验——源文件存在、页面存在、**源文件当前 sha 与清单不符报 `source drifted`**（L142-L147，防止页面与清单一起过期仍通过）、页面文本必须内嵌 `sha256: <清单值>`（L149-L150）、四个必备章节（`## 职责/## 关键实现/## 依赖与契约/## 风险与边界`，L48）与占位符正则（L49，覆盖常用英文占位缩写与中文占位词）检查；错误打印前 40 条（L159-L162），仅在零错误且计数满额时返回 0（L163）。
- `main`（L166-L174）：`--rebuild`/`--verbose` 两个开关，rebuild 恒返回 0。

## 依赖与契约

仅依赖 Python 标准库（argparse/csv/hashlib/re/subprocess/pathlib）。工作根为脚本上级目录（L22），固定读取 `docs/wiki` 下的 manifest 与 pages；`git ls-files` 带 `-c core.quotepath=false` 保证中文路径原样（L54-L56）。页面路径规则为 `pages/<源相对路径>.md`（L81-L82）。CI 的 docs-gates 与人工验收均以本脚本退出码为门禁。

## 风险与边界

- 校验的是"页面与源文件 sha 对齐 + 章节结构"，不校验页面内容语义是否与源码事实一致——语义正确性仍依赖生成流程与人工审阅。
- `SPECIAL`/`EXT`/`EXCLUDES` 是唯一范围口径：新增未登记扩展名会落入 unclassified 而不报错（仅计数打印），新代码类型需同步更新本文件。
- 页面正文正常行文包含占位缩写字样（大小写不敏感、`\b` 词界）会被占位符正则误判，需改写措辞而非放宽规则。
- sha 校验基于工作区文件内容；页面生成后源文件若被格式化/换行改动，即使语义未变也会触发 drift。
