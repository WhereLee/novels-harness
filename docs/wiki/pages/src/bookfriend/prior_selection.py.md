# src/bookfriend/prior_selection.py
- sha256: f25825d15c47ef7ceffdb6ff9d845dbaf69ff1cb4e694b75bd4df62b4c995fbd
- category: code
- loc: 649
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 手动/命令行选择阅读先验：以 selection probes 对比 baseline、active 与候选先验的通过数与成本，胜者晋升为该书 active。
- 定义运行记录与报告数据结构（ProbeRun、ConditionScore、SelectionReport），并把报告原子写入知识目录 prior_selection.json。
- 提供 probes JSON 导入与 CLI 入口（--book/--model/--probes-file/--dry-run 等）。

## 关键实现
- `_stable_probe_id`（L129-L133）：以 book_id+question 的 sha1 前 12 位生成稳定 probe id。
- `_expect_configured`（L136-L142）：必须配置 must_include/must_exclude/judge/min_citations 之一才视为可判定探针。
- `_citation_count`（L145-L156）：只统计 tool_trace 中 read_chapter 次数，注释明确搜索结果不算引用。
- `_check_probe`（L159-L183）：status 非 ok 或回答为空失败；must_include 全部需出现在答案（大小写不敏感），must_exclude 出现即失败；min_citations 用 read_chapter 次数比较。
- `_usage_add`（L186-L191）：非数值用量项跳过。
- `_score_condition`（L194-L217）：聚合 total/passed/pass_rate 与平均工具调用、耗时、prompt tokens。
- `PriorSelectionRunner.__init__`（L221-L232）：持有 BookRecord、agent_factory、可选 judge 与 KnowledgeStore，报告路径为 knowledge_root/prior_selection.json。
- `_run_condition`（L234-L313）：用先验文本构造 agent，逐 probe 执行 `run_question`；通过后若配置 judge 再跑 `ProbeJudge.judge`，judge 不通过则改判失败；单 probe 异常记为 status=error 不中断整轮；汇总用量并返回 ConditionScore。
- `_fitness`（L315-L322）：排序键为通过数优先，其次工具调用、耗时、先验字数（均取负）。
- `_approved`（L324-L339）：胜者通过数须高于参照；工具调用不得超过参照 1.2 倍 +2；耗时不得超过 1.15 倍 +10s；先验字数 ≤800；否则给出拒绝原因。
- `run`（L341-L512）：selection probes 仅取非 holdout 且已配置；holdout probes 取 holdout/kind=holdout 且已配置；候选取前 max_candidates（至少 1 个）。无探针返回 no_probes、无候选且无 active 返回 no_candidates；dry_run 只报告数量并跳过写报告（L403-L423）；正式跑 baseline、active（若有）、各候选（排除与 active 同 id 者），参照取 active 或 baseline；无候选先验返回 no_candidates 并写报告；胜者经 `_approved` 判定；若通过且存在 holdout，跑 holdout_reference/holdout_winner，holdout 通过数下降则改判拒绝（reason=“holdout 通过数下降”）；通过则 `promote` 并标 promoted，否则 rejected；最后写报告返回。
- `_write_report`（L514-L517）：dry_run 不落盘，否则 `write_json_atomic`。
- `_default_library_root`（L520-L524）：环境变量 BOOKFRIEND_LIBRARY_ROOT，缺省 PROJECT_ROOT/data/library。
- `import_probes`（L527-L560）：接受数组或含 probes 数组的对象；逐条构造 ProbeCase（缺 id 用稳定 id），创建失败（重复）跳过，返回导入数。
- `main`（L597-L650）：load_env、Library.get 取书、可选导入 probes、校验 provider api_key、构造 ProductionHarness 与 ProbeJudge，finally 关闭 harness；退出码对 promoted/rejected/dry_run/no_candidates 为 0，其余为 1。
- CLI 参数（L563-L594）：--book 必填，--library-root、--model（缺省 mimo-flash）、--max-candidates、--probes-file、--dry-run。

## 依赖与契约
- imports：`novel_harness.config`（PROJECT_ROOT/get_model/get_provider_config/load_env）、`.harness.llm.compat.make_client`、`.knowledge`（KnowledgeStore/PriorVersion/ProbeCase/write_json_atomic）、`.library`（BookRecord/Library）、`.probe_judge.ProbeJudge`。
- 与 Agent 的契约：`run_question(question)` 返回对象需含 status/answer/tool_trace/usage/elapsed_ms。
- 与 ProbeJudge 的契约：`judge(probe, answer)` 返回 (passed, reason, usage dict)。
- 报告字段（status/approved/winner_id/baseline/active/candidates/holdout_*）是外部读取格式。

## 风险与边界
- `_approved` 阈值（1.2 倍 +2、1.15 倍 +10s、800 字）是硬编码策略，小样本下波动大；注释说明允许绝对增量以保护“多查一次原文”。
- `holdout_winner.passed < holdout_baseline.passed` 才拒绝（L487-L489），通过数持平不会阻止晋升。
- CLI 中 `ProductionHarness` 与 harness.provider 检查在 dry_run 下仍会构造 harness，只是不调模型。
- 候选晋升后不清理失败候选；报告覆盖写，无历史保留。
