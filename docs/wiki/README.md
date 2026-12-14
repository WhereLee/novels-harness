# btxt v2 代码 Wiki（独立生成，基于仓库内文件）

本 wiki 不依赖任何外部知识库服务，全部产物在本仓库内：`docs/wiki/manifest.csv`（全量清单）、`docs/wiki/pages/**`（逐文件页面）、`scripts/wiki_validate.py`（覆盖校验器）。所有页面结论必须来自对应源文件的逐行阅读；docs 与注释仅作导航。

## 范围与口径

- 纳入：`git ls-files` 中全部代码、测试、脚本与部署/CI 配置（扩展名与特殊文件名见校验器 `EXT`/`SPECIAL`）。
- 清单规模：**547 个文件 / 100,194 行**（code 365、test 136、config 46）。
- 排除项（由校验器自动计数打印，不允许口头裁剪）：
  - `docs/**`（179，文档整顿另行处理）、根级 `*.md` 与 `web-next/README.md`（5）
  - `web*/dist/**`、`web-next/test-results/**`（构建产物/测试产物）
  - `package-lock.json`（2，依赖锁）、`*.png` 视觉基线（5）、`*.svg`/`robots.txt`（图标与静态声明）
  - `data/**`（1）、`.qoder/repowiki/wiki_plan.yaml`（仓库元数据）
- 完整性证明：`python scripts/wiki_validate.py` 对账"清单↔版本库↔页面 sha256"，全过才 exit 0；`--rebuild` 重新扫描版本库重建清单（清单本身不作为范围依据，防"清单漏项"）。

## 页面规范（校验器强制）

每个页面位于 `docs/wiki/pages/<源路径>.md`，必须包含：

- 头部 `sha256: <源文件 sha256>`（与清单一致）与 `category`、`loc`
- 四个必备章节：`## 职责`、`## 关键实现`（符号与行号）、`## 依赖与契约`、`## 风险与边界`（无风险时写"未发现显式风险"）
- 禁止占位符（TODO/待补/TBD/xxx 等字样会被校验器判失败）

## 批次与进度

- 批次清单：`docs/wiki/.batches/batch-*.txt`（20 批，LOC 与文件数双约束），索引见 `docs/wiki/.batches/index.txt`。
- 进度以校验器输出为准：`coverage: N/547 pages valid`。README 不重复记录可变计数，避免漂移。

## 再生成

代码变更后：`python scripts/wiki_validate.py --rebuild` 刷新清单 → 只会报告 sha 不匹配的页面 → 按批次重生成受影响页面 → 再次校验。任何"完成"声明必须以校验器 `coverage: 547/547` 与 exit 0 为证据。
