# tests/test_harness_v1_03_batch.py
- sha256: bf34fda8437dc90f0a5aba013c4ef4066a88cc6c4a350e7538225cec941728e7
- category: test
- loc: 288
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 execute_tool_batch 的并行调度：真实重叠、结果按模型顺序、exclusive 调用形成屏障。
- 覆盖 max_parallel 上限、批量前/中取消的合成结果与顺序保留。
- 覆盖异常兜底：输出映射异常、注册表合成冲突、准备失败与 max_parallel 参数校验。

## 关键实现
- `registry`/`call`（L22-L30）：批量注册工具并按 name 构造 ToolCallBlock(text 参数)。
- `test_parallel_tools_actually_overlap`（L33-L53）：两个 concurrency_safe 工具用 threading.Barrier(2) 证明并发执行，结果均无错误。
- `test_results_keep_model_order_when_completion_order_differs`（L55-L69）：slow/fast 完成后结果顺序仍为 [slow, fast]。
- `test_exclusive_call_forms_a_barrier`（L71-L114）：a(安全)、b(不安全)、c(安全) 的执行事件严格为 a-start/a-end/b-start/b-end/c-start/c-end。
- `test_max_parallel_limits_in_flight_calls`（L117-L144）：三调用上限 2 时观测峰值并发为 2。
- `test_abort_before_batch_creates_ordered_synthetic_results`（L147-L168）：预先取消时两条结果均为 TOOL_ABORTED_BEFORE_DISPATCH 且 execute 未被调用。
- `test_abort_during_batch_drains_started_and_skips_remaining`（L170-L197）：0.02s 后取消，首个结果为 TOOL_ABORTED、第二个为 TOOL_ABORTED_BEFORE_DISPATCH。
- `test_abort_during_a_single_call_marks_batch_aborted`（L200-L218）：单调用取消时 batch.aborted=True 且结果码为 TOOL_ABORTED。
- `test_exclusive_dispatch_failure_is_contained`（L221-L231）：工具返回重写了 items() 的映射对象，错误收敛为 INVALID_TOOL_OUTPUT。
- `test_composition_errors_become_structured_results`（L234-L244）：两个子注册表含同名工具，include 合成后调用得 TOOL_COMPOSITION_ERROR。
- `test_max_parallel_must_be_a_positive_integer`（L247-L255）：0/-1/1.5/True 均必须抛 ValueError（含 bool 拒绝）。
- `test_prepare_failure_keeps_its_order`（L258-L269）：第一条缺 text 参数判 INVALID_ARGS 并保持首位，第二条正常。
- `test_exclusive_candidate_is_prepared_only_once`（L272-L288）：pre_execute 记录显示按 a/b/c 各准备一次。

## 依赖与契约
- 被测模块：bookfriend.harness.tools（execute_tool_batch/ToolPipeline/ToolRegistry/ToolBatchResult/ToolCallBlock、错误码 INVALID_ARGS/TOOL_ABORTED/TOOL_ABORTED_BEFORE_DISPATCH）、harness.llm.cancel.CancelToken。
- 辅助模块：v1_03_helpers.make_tool 支持 concurrency_safe 谓词。
- 结果契约：返回顺序与入参一致；每条 result 含 call/name/is_error/value/error。

## 风险与边界
- 并发用例使用 Barrier 与 sleep(0.02-0.05) 的时序假设，单核或高负载环境可能抖动（Barrier 有 1s 超时）。
- 未覆盖超时中止路径与工具级 timeout 参数；也未覆盖 batch 内同一 call_id 重复场景。
- 断言依赖具体错误码常量，新增错误分类时需同步。
