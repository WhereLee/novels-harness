# src/bookfriend/metrics.py
- sha256: 3346e6ed60b63821ae7ca3424cc41db87a8fdd501d10817f25dd87e750eafcff
- category: code
- loc: 96
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 提供进程内回合指标存储：记录每回合延迟、token、工具调用、引号数、重试与回退原因。
- 生成最近窗口的分位数与均值快照，并附带 LLM 计数器与熔断快照。
- 注释声明这不是 Prometheus，而是单用户本地应用的可读快照。

## 关键实现
- `TurnMetrics`（L10-L26）：frozen 记录 ts、session_id、turn_id、status、elapsed_ms、ttft_ms、llm_calls、tool_calls、quoted、chars、prompt/completion_tokens、retries、fallback_reason、error_kind。
- `_percentile`（L29-L34）：空列表返回 0，否则排序后按 round(pct/100*(n-1)) 取索引并夹取边界。
- `MetricsStore.__init__`（L44-L47）：锁、maxlen 默认 200 的 deque 与 Counter 总量。
- `record`（L49-L62）：加锁后追加；累计 turns、按 status 分桶、chars、prompt/completion_tokens、retries、quoted；fallback_reason 非空计 fallback_turns；error_kind 非空按 error: 前缀分桶。
- `snapshot`（L64-L96）：加锁复制 recent 与 totals；ttft 仅统计大于 0 的值；输出 totals、recent_count、latency 的 p50/p95（elapsed 与 ttft）、usage 的平均 llm_calls/tool_calls（空为 0）、llm_counters()、circuit_snapshot() 与最近 20 条 asdict 记录。

## 依赖与契约
- 依赖 `bookfriend.harness.llm.compat` 的 circuit_snapshot 与 llm_counters。
- 契约：快照键为 totals/recent_count/latency/usage/llm/circuits/recent；总数只增不减（deque 满后仍累计）。
- 线程安全通过单一 threading.Lock。

## 风险与边界
- totals 与 recent 窗口不同步：recent 只保留最近 200 条，分位数不覆盖历史。
- 锁内仅复制引用列表，asdict 在锁外执行（recent 元素为 frozen，安全）。
- status/error_kind 值直接拼入 Counter 键，未做取值约束，键空间由调用方控制。
