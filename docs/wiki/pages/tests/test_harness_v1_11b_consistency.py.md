# tests/test_harness_v1_11b_consistency.py
- sha256: 26db274e8a97baaf5d418087e22f46a411b3b91ee5e6296687af7a27cc2fc94b
- category: test
- loc: 108
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 验证同步评测（EvalRunner 直接运行）与异步作业（KnowledgeJobs 提交 eval）产出的报告结构一致（模块 docstring 标注 D-93）。
- 覆盖 JobRegistry 提交、轮询、收敛与清理的运行路径。
- 覆盖带 must_include 与 min_citations 的 ProbeCase 评测输入装配。

## 关键实现
- `FakeAgent`（L17-L41）：run_question 返回固定 ProbeAnswer，status=ok，usage 含 prompt/completion/reasoning/cached/cache_miss/llm_calls/tool_calls/web_calls，tool_trace 含一条 read_chapter。
- `prepare`（L44-L64）：BookRecord.bind 到 tmp_path/book-1，创建并 promote 先验 p1，创建 probe-1（must_include 一阳指、min_citations=1）。
- `run_as_job`（L67-L87）：JobRegistry(max_concurrent_per_owner=2) 挂控制器后 KnowledgeJobs.submit(kind="eval")，每 0.01s 轮询直至状态非 running；5 秒未收敛抛 AssertionError("job did not settle")；finally 中 detach 并 dispose_all。
- `stable`（L90-L93）：剔除 created_at 字段，用于跨运行比较报告。
- `test_sync_and_async_eval_reports_share_structure`（L96-L108）：同步分支直接 EvalRunner(...).run().to_dict()，异步分支取 job["result"]；断言键集合相同、稳定化后完全相等、status 属于 passed 或 insufficient。

## 依赖与契约
- 被测模块：bookfriend.evaluation.EvalRunner（构造为 (record, prior->agent 工厂)）、bookfriend.harness.jobs.JobRegistry、bookfriend.harness.knowledge.KnowledgeJobs、bookfriend.harness.knowledge.probe.ProbeAnswer。
- 磁盘契约：BookRecord.knowledge_root 下的 priors/probes 存储与作业结果字典。
- fixture：tmp_path，同步与异步分别使用 sync、async 子目录。

## 风险与边界
- 轮询依赖真实时钟，5 秒上限在慢机上可能不足，表现为 job did not settle。
- FakeAgent 忽略 prior 参数，未覆盖按先验内容差异化回答的分支。
- stable 只剔除 created_at，报告若新增其他时间字段则相等断言失效。
