# src/bookfriend/usage.py
- sha256: 27dee86ec16d58413cc6ce72a6478e3d98694221ea77c3b7c8ba76313dc05d03
- category: code
- loc: 37
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义用量累加器 `Usage`，统计提示/补全/推理/缓存 token 与 LLM、工具、联网调用次数。
- 提供 `add(response)` 从一次 LLM 响应累加，`as_dict()` 输出对外统计字典。
- 作为跨模块共享的轻量可变计数器，服务端与旧版运行路径共用。

## 关键实现
- `Usage`（L8-L37）：普通 dataclass，七个整型字段默认 0——`prompt_tokens`、`completion_tokens`、`reasoning_tokens`、`cached_tokens`、`llm_calls`、`tool_calls`、`web_calls`（L10-L16）。
- `add`（L18-L23）：累加四个 token 字段并把 `llm_calls` 加一；不触碰 `tool_calls`/`web_calls`，这两项由调用方自行累加。
- `as_dict`（L25-L37）：输出包含 `cache_miss_tokens = max(0, prompt_tokens - cached_tokens)` 的派生字段（L31-L33），其余为八项累计值。

## 依赖与契约
- 依赖 `harness.llm.compat.LLMResponse`（L5）读取其 `prompt_tokens`、`completion_tokens`、`reasoning_tokens`、`cached_tokens` 四个属性。
- 调用方：`server.py` L54 导入、L497 与 L783 处构造；`app/runtime.py` L74 导入、L1199 构造 `self.usage`；`app/probe.py` L27 导入并在 L84 构造、L196 起做字段级合并；`librarian.py` L32、`book_map.py` L12、`tools.py` L20 亦使用。
- 输出键契约：`as_dict()` 的八个键是统计上报的格式，`cache_miss_tokens` 为派生值而非累计状态。

## 风险与边界
- `add` 只累加 LLM 维度，`tool_calls` 与 `web_calls` 需外部写入，容易漏计（调用方需自行维护）。
- 非线程安全：普通可变对象无锁，多线程并发 `add` 存在丢更新风险。
- 派生 `cache_miss_tokens` 用 `max(0, ...)` 兜底（L31-L33），但若 `cached_tokens` 超过提示量说明上游统计口径不一致，此处静默吞掉。
- `harness/llm/compat.LLMResponse` 与 harness 新流式类型属于两套词汇，本模块只服务兼容路径。
