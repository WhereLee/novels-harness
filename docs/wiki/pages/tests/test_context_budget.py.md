# tests/test_context_budget.py
- sha256: 563ccbd9475b5359b25203a5000eb6eeb94cc9e3d8e6bd85a7024be9ea792f69
- category: test
- loc: 112
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 ContextBudget 默认值与环境变量解析（支持 K 后缀）。
- 验证预算顺序约束：compact_at 必须小于 context、keep_recent 小于 compact_at、tool_result 不超过 context。
- 验证 TokenEstimator 对中文的保守估算、工具定义单独计数及按实测 usage 校准。
- 文件末尾定义未被使用的 _result 助手（构造 ProbeAnswer）。

## 关键实现
- `test_context_budget_defaults`（L14-L22）：默认 context 650000、output_reserve 65536、compact_at 520000、keep_recent 120000、tool_result 120000、summary 2000。
- `test_context_budget_reads_env_with_k_suffix`（L25-L38）：BOOKFRIEND_CONTEXT_TOKENS=700K 等变量经 from_env 解析为 700000/560000/100000/12000 等数值。
- `test_context_budget_rejects_invalid_order`（L41-L47）：三组非法组合均抛 ValueError。
- `test_token_estimator_is_conservative_for_chinese`（L50-L57）：1000 个汉字估算落在 [1000, 1200]。
- `test_token_estimator_counts_tools_separately`（L59-L79）：estimate_request 带 tools 时估算严格大于不带。
- `test_token_estimator_calibrates_toward_actual_usage`（L82-L92）：observe(raw, 700) 后 calibration<1.0、adjust 结果下降，且 clamp_calibration 对合法值不改写。
- `_result`（L95-L112）：定义但本文件未调用，构造 ProbeAnswer 以 history/trace 入参。

## 依赖与契约
- 依赖 bookfriend.context（ContextBudget、TokenEstimator、clamp_calibration）与 harness.knowledge.probe.ProbeAnswer（仅 _result 助手）。
- 环境契约：BOOKFRIEND_CONTEXT_TOKENS、BOOKFRIEND_OUTPUT_RESERVE_TOKENS、BOOKFRIEND_COMPACT_AT_TOKENS、BOOKFRIEND_KEEP_RECENT_TOKENS、BOOKFRIEND_TOOL_RESULT_TOKENS、BOOKFRIEND_COMPACTION_SUMMARY_TOKENS；K 后缀表示千。
- 使用 monkeypatch 隔离环境变量；无文件依赖。

## 风险与边界
- 断言默认常量数值（650000/65536/520000 等）为硬编码，模型默认配置调整会破坏。
- 中文估算区间 [1000,1200] 依赖启发式系数，公式变更会越界。
- `_result` 助手未被使用，属于未覆盖代码；环境变量非法值（非数字）的解析行为未验证。
