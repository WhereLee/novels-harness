# src/bookfriend/evaluation.py
- sha256: 4058a52806ab36de6511317a71cf981dadeebbf303fb0190ad0ebcb1e84c6944
- category: code
- loc: 332
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 实现按书库记录运行的回归评测：对当前 active 先验逐条执行评测探针，统计通过率并落盘 eval_report.json。
- 支持可选的 LLM 判卷（ProbeJudge）：规则判定通过且探针声明 judge 时才追加判分。
- 与上一份报告对比，在探针集合未变化时计算通过率 delta，并对回退做否决。
- 提供 `python -m` 命令行入口 `main`，从环境与参数装配模型、harness 与书库。

## 关键实现
- `EvalReport`（L37-L58）：报告数据类，含 status / book_id / passed / passed_count / total / pass_rate / min_pass_rate / previous_pass_rate / delta / active_prior_id / runs / usage / error / created_at / probe_set_hash；`to_dict()`（L55-L58）把 runs 展开为 dict。
- `_probe_set_hash`（L65-L84）：按探针 id 排序后对 id/question/expect/holdout/kind 做 sort_keys JSON 序列化，取 sha1 前 16 位，作为报告可比性指纹。
- `_load_previous`（L87-L94）：读取旧报告，文件缺失或 JSON 解析失败时返回 None。
- `EvalRunner.__init__`（L98-L111）：记录 min_pass_rate 并夹在 [0,1]，构造 KnowledgeStore，报告路径固定为 `<knowledge_root>/eval_report.json`。
- `EvalRunner.run`（L113-L254）：收集 cases 并按 `_expect_configured` 过滤；无探针时写 status=no_probes 报告；取 active 先验文本与 id 构造 agent；逐探针执行 `run_question`、`_check_probe`，命中 judge 条件时调用 `self.judge.judge` 并以 "judge: " 前缀覆盖 reason；单探针异常被捕获记录为 error 运行，不影响整体（L193-L209）。
- `_score_condition`（L210-L215）：按 active / baseline 条件聚合 ProbeRun 得到 score；previous 仅在同 probe_set_hash 时参与 delta 与回退否决（L219-L235），已通过但 delta<0 时置 passed=False。
- `_write`（L256-L257）：用 `write_json_atomic` 原子写报告。
- `_default_library_root`（L260-L264）：优先环境变量 BOOKFRIEND_LIBRARY_ROOT，否则 PROJECT_ROOT/data/library。
- `build_parser`（L267-L293）：--book 必填；--library-root；--model 默认取 BOOKFRIEND_MODEL 或 mimo-flash；--min-pass-rate 默认 0.8；--no-holdout 关闭 holdout 探针。
- `main`（L296-L328）：load_env 后取书、取模型与 provider，缺 api_key 返回 2；构造 ProductionHarness 与 build_probe_factory，跑评测后 finally 关闭 harness；打印报告 JSON，status=passed 返回 0 否则 1。

## 依赖与契约
- 依赖 novel_harness.config（PROJECT_ROOT、get_model、get_provider_config、load_env）、`.harness.llm.compat.make_client`、`.knowledge`（KnowledgeStore、write_json_atomic）、`.library`（BookRecord、Library）、`.probe_judge.ProbeJudge`、`.prior_selection`（ProbeRun 与判定辅助）、`.app.runtime.ProductionHarness`、`.app.probe.build_probe_factory`。
- agent_factory 契约为 (prior_text, prior_id) -> ProbeAgent，需提供 `run_question(question)` 且返回带 answer / status / usage / elapsed_ms / tool_trace 的对象。
- 报告文件被当作跨次运行状态读取：字段 probe_set_hash 与 pass_rate 是回归比较契约。

## 风险与边界
- 探针集合一旦变化即不可比：不做 delta、也不做回退否决，可能掩盖真实回退。
- judge 仅在规则通过且 expect.judge 为真时执行，判分 usage 被累加进 run_usage；判卷失败直接翻转 passed。
- 空探针集合时 status=no_probes，进程退出码为 1（非 passed），调用方需区分这是配置缺失还是评测失败。
