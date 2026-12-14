# tests/test_prior_selection.py
- sha256: 1905e573874b05318c4474fd58cc36dea8dd2a2d9f8970997b53408ef3aefaaf
- category: test
- loc: 243
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 PriorSelectionRunner 的先验候选评测与晋级/拒绝判定（含 holdout 回归）。
- 验证基线（无先验）与每个候选先验分别跑探针，三次工厂调用与报告落盘。
- 验证 dry_run 不调用代理、无探针时返回 no_probes。
- 单测引用计数 `_citation_count`：搜索命中不计入引用。

## 关键实现
- `make_record`（L18-L41）：在 tmp_path 下构造 book-1 的 raw/001_第一章.txt 与 manifest.json，返回绑定根目录的 BookRecord。
- `make_prior`（L44-L51）/`make_probe`（L54-L71）：分别向 knowledge.priors 与 knowledge.probes 写入先验与探针（可选 holdout）。
- `FakeAgent`（L74-L120）：按 prior_id 产生答案与 tool_trace；p_good 在正常探针答"一灯用一阳指"并带 read_chapter 轨迹，p_bad 空轨迹答"不知道"；holdout_fail 时把 holdout 答案改错。
- `setup`（L123-L159）：建立存储、两条 real 探针（可选 holdout-1），工厂函数记录传入的 prior_id。
- `test_search_hits_do_not_count_as_citations`（L162-L181）：search_text 的 hits 不入引用，read_chapter 观察计 1 条。
- `test_selection_promotes_improved_prior`（L184-L195）：状态 promoted、approved、winner_id=p_good，活跃先验切换为 p_good，calls 为 3 个不同 id（含空串基线），prior_selection.json 落盘。
- `test_selection_rejects_when_no_candidate_improves`（L198-L208）：归档 p_good 后状态 rejected，活跃先验为 None。
- `test_selection_rejects_on_holdout_regression`（L211-L221）：holdout 通过数低于基线时 rejected，且报告保留 holdout_baseline/holdout_winner。
- `test_selection_dry_run_does_not_call_agents`（L224-L231）：dry_run 状态且 calls 为空，selection_probes 为 2。
- `test_selection_no_probes`（L234-L243）：无探针时 no_probes、approved=False。

## 依赖与契约
- 依赖 bookfriend.prior_selection（PriorSelectionRunner、_citation_count）、bookfriend.knowledge（KnowledgeStore/PriorStore/PriorVersion/ProbeCase）、bookfriend.library.BookRecord、harness.knowledge.probe.ProbeAnswer。
- 文件契约：知识根目录下写入 prior_selection.json；raw 目录含 manifest.json 与章节文本。
- 工厂签名 `factory(prior_text, prior_id)` 对应 runner 构造参数；探针 expect 使用 must_include 与 min_citations。

## 风险与边界
- 直接调用下划线私有函数 `_citation_count`，重构区域逻辑会破坏用例。
- 依赖 FakeAgent 的中文字符串匹配（"王重阳"判定 holdout），探针问题文本改动会改变分支。
- 未覆盖并发选择或先验内容很长时的分块行为；报告字段仅断言子集。
