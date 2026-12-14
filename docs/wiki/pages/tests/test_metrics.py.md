# tests/test_metrics.py
- sha256: 5b17e89922999b0658dbba8f902cbb377765cde2b52df302314550127e13953b
- category: test
- loc: 53
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 MetricsStore 记录轮次指标后的快照聚合口径。
- 验证状态、回退、错误种类三类计数维度。
- 验证延迟分位数（p50/p95）与 recent 列表的保留。

## 关键实现
- `item`（L6-L25）：构造完整 TurnMetrics，默认 ts/session_id/turn_id/status=ok、elapsed_ms=1000、ttft_ms=500、llm_calls=2、tool_calls=1、quoted=1、chars=100、prompt_tokens=1000、completion_tokens=100、retries=0、fallback_reason 与 error_kind 为空串，允许 overrides 覆盖。
- `test_metrics_snapshot_aggregates_and_percentiles`（L28-L53）：记录两条（各为 ok/1000ms/quoted=1 与 error/3000ms/fallback_reason=timeout/error_kind=timeout）；snapshot 的 totals 断言 turns=2、status:ok=1、status:error=1、fallback_turns=1、error:timeout=1。
- 同用例 L50-L53：latency.p50_elapsed_ms 为 1000、p95_elapsed_ms 为 3000；recent_count 为 2 且 recent 长度 2。

## 依赖与契约
- 被测模块：bookfriend.metrics 的 MetricsStore 与 TurnMetrics。
- 快照契约：顶层键 totals、latency、recent_count、recent；totals 以 "status:<值>" 与 "error:<值>" 形式生成计数字典，并单列 fallback_turns；latency 以 "<分位>_elapsed_ms" 命名。
- 无 fixture、网络或磁盘依赖。

## 风险与边界
- 仅两条样本，分位数结论无法反映插值算法在偶数/奇数样本下的差异。
- 断言依赖键名字符串格式（status:/error:/p50_elapsed_ms），命名调整即失败。
- 未覆盖 recent 容量上限、并发写入与 ts 排序等行为。
