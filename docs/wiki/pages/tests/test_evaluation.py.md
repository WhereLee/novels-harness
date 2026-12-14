# tests/test_evaluation.py
- sha256: c19c9132e0ad827dde26d0b5d636e26c07b7edf41cf0f6805beb61a917387657
- category: test
- loc: 202
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 EvalRunner 的探针评测：通过/失败状态、通过计数与活跃先验标注、报告落盘。
- 验证探针集合哈希随内容变化、与上一次报告比较的回归门。
- 验证 judge 语义裁决可使评测失败并累计 usage。
- 验证无探针时状态为 no_probes。

## 关键实现
- `make_record`（L13-L36）：构造 book-1 的 raw 章节文本与 manifest.json，返回绑定的 BookRecord。
- `FakeAgent`（L39-L68）：good 为真时 real 探针答"一灯用一阳指"、holdout 答"先天功"并带 read_chapter 轨迹；否则答"不知道"且空轨迹；返回 ProbeAnswer 含 usage 统计。
- `prepare`（L71-L101）：写入并 promote 先验 p1，创建 probe-1 与可选 holdout-1。
- `test_probe_set_hash_changes_when_probe_content_changes`（L104-L118）：expect 内容不同导致 `_probe_set_hash` 不同。
- `test_eval_passes_with_good_agent`（L121-L132）：status=passed、passed_count=2、total=2、active_prior_id=p1，eval_report.json 落盘。
- `test_eval_fails_with_bad_agent`（L135-L143）：status=failed、passed=False、passed_count=0。
- `test_eval_gate_rejects_regression_from_previous_report`（L146-L159）：先通过后失败时 previous_pass_rate=1.0、delta<0。
- `test_eval_judge_can_reject_semantic_error`（L162-L192）：注入 FakeJudge 返回失败后，runs[0].passed=False、error 含 "judge"、usage["llm_calls"]>=1。
- `test_eval_without_probes`（L195-L202）：无探针时 no_probes 且 passed=False。

## 依赖与契约
- 依赖 bookfriend.evaluation（EvalRunner、_probe_set_hash）、bookfriend.knowledge（KnowledgeStore、PriorVersion、ProbeCase）、bookfriend.library.BookRecord、harness.knowledge.probe.ProbeAnswer。
- 文件契约：知识根下 eval_report.json；raw/manifest.json 供书籍内容读取。
- judge 契约：`judge(probe, answer)` 返回 (passed, reason, usage_dict)。

## 风险与边界
- 直接引用下划线私有 `_probe_set_hash`，实现重命名会破坏用例。
- 断言依赖报告字段（status/passed_count/total/previous_pass_rate/delta/usage），字段改名会破坏契约测试。
- judge 使用替身，未验证真实 LLM judge 解析路径；未覆盖并发评测。
