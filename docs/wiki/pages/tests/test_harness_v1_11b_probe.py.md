# tests/test_harness_v1_11b_probe.py
- sha256: e4f3829084eceb57d6c47d46522ba774894e7d953d85bf7c79e2b237ede15823
- category: test
- loc: 618
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 `HarnessProbeRunner` 在真实 AgentLoop 上的问答探针执行（L95-L119）。
- 验证 `KNOWLEDGE_DENY` 与 `knowledge_tool_filter` 对无人值守工具的拒绝（L121-L138、L289-L296）。
- 覆盖 `fold_events` 把事件流折叠为答案、状态、工具轨迹与 token 统计（L153-L223、L377-L406）。
- 校验 CLI 接线：先验筛选 dry-run 与 evaluation 主流程的 harness 工厂（L262-L286、L464-L526）。

## 关键实现
- `make_probe`（L43-L92）：写 `raw/manifest.json` 与 `0001.txt`，构造 harness 并替换 `llm`、`route_plan`、`model`、`provider` 指向脚本适配器。
- `test_probe_answers_on_the_agent_loop`（L95-L119）：断言 `status=="ok"`、usage 的 prompt 12/completion 7、`tool_calls==0` 与空 trace。
- `test_probe_tool_filter_denies_unattended_tools`（L121-L138）：首个请求携带 schema，`KNOWLEDGE_DENY` 中工具全部缺席，`read_chapter` 保留。
- `test_fold_links_tool_observations_and_maps_abort`（L153-L204）：`tool/result.source_event_seqs=(2,)` 关联调用；`aborted` 映射为 `cancelled`。
- `test_fold_defaults_to_failed_without_terminal_reason`（L207-L222）：无 `turn/end` 时状态 `failed`，仍保留半句答案。
- `test_denied_tool_request_cannot_hang_the_probe`（L242-L259）：被拒的 `ask_user` 得到 `unknown tool "ask_user"` 观测，探针继续作答。
- `test_time_budget_abort_is_terminal`（L363-L374）：`time_budget_s=1e-6` 后状态必须为 `cancelled`。
- `test_exception_path_keeps_partial_trace_and_usage`（L423-L461）：覆写 `_build` 注入 `when_idle` 后抛错，答案与 trace 仍保留。
- `test_fold_derives_cache_miss_and_reasoning_tokens`（L377-L406）：`cache_miss_tokens==7`、`reasoning_tokens==2`；`test_cache_miss_never_goes_negative`（L557-L579）断言不下溢。
- `test_legacy_usage_sums_outer_and_loop_usage`（L582-L618）：合并旧 `Usage` 与循环统计，并验证 cache miss 钳到 0。

## 依赖与契约
- 依赖 `v1_04_helpers` 的 `ScriptedAdapter`、`text_script`、`tool_script`、`error_script`。
- 依赖 `bookfriend.app.probe`（`HarnessProbeRunner`、`_legacy_usage`）、`bookfriend.app.runtime.ProductionHarness`。
- 依赖 `bookfriend.harness.knowledge`（`KNOWLEDGE_DENY`、`fold_events`、`knowledge_tool_filter`）与 `harness.llm.RoutePlan`。
- 夹具目录契约：`record.root/raw/manifest.json` 与 `raw/0001.txt`，`corpus_fingerprint="fp-probe"`。

## 风险与边界
- 用例直接替换 harness 的 `llm`、`route_plan`、`model`、`provider`（L78-L91），字段改名即失败。
- `test_exception_path_keeps_partial_trace_and_usage`（L435-L451）覆写实例属性 `runner._build`，属私有接口耦合。
- `test_time_budget_abort_is_terminal`（L374）接受 `("", "迟到答案")` 两种结果，断言较宽松。
- 未覆盖多轮真实模型对比与 holdout 判分逻辑，`ProbeJudge` 在 CLI 用例中被替换为返回 `None`（L512）。
