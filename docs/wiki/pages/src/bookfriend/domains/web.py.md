# src/bookfriend/domains/web.py
- sha256: fce3964154b396cdc1acb110f77a7ede3e7f465b74f4bf7dbc2b1cc22af5e487
- category: code
- loc: 188
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 为小说域 web_search 工具提供基于 provider 原生搜索工具的非流式 HTTP 客户端。
- 组装 chat/completions 请求（带 provider 原生 web_search 工具声明），解析正文、annotations 来源与 usage。
- 把 token 用量注入外部 usage 记账对象，并返回结构化搜索结果字典。

## 关键实现
- `_headers`（L22-L29）：统一 Bearer 认证；provider 名为 mimo 时额外加 `api-key` 头。
- `_native_tools`（L32-L47）：mimo 返回 web_search 工具（max_keyword 5、force_search、limit 10）；deepseek 返回 deepseek_web_search 与 deepseek_read_url 两个工具；其他 provider 抛“未知 provider”。
- `_as_int`（L50-L54）容错转 int；`_cached_tokens`（L57-L72）依次查 input/prompt_tokens_details.cached_tokens 与 prompt_cache_hit_tokens 等键；`_reasoning_tokens`（L75-L82）同理。
- `WebSearcher.__init__`（L94-L102）：持 provider、model 与外部 usage 记账对象。
- `search`（L104-L185）：构造中文系统提示与 user 消息，temperature 0.2、stream=False；用 urllib 以 provider.timeout 超时 POST；HTTPError 读取前 300 字节错误体后抛 RuntimeError；其他网络异常统一包装；解析 choices[0].message，缺 message 时抛错并附带 raw 前 300 字节；annotations 优先取 message 级再退回顶层；调用 `self.usage.add` 并以 AttributeError 兜底；用 `extract_sources` 产出 sources；返回 query、brief（空时给出固定提示）、sources 与含 latency_ms 的 web_usage。

## 依赖与契约
- 依赖 novel_harness.config 的 ModelSpec、ProviderConfig（base_url/api_key/name/timeout），以及 `.novel.pack.extract_sources`。
- 依赖 urllib.request/urllib.error 标准库，无第三方 HTTP 客户端。
- 输出契约：`{"query", "brief", "sources", "web_usage": {prompt_tokens, completion_tokens, latency_ms}}`。

## 风险与边界
- 同步阻塞请求，无重试与退避，仅依赖 provider.timeout。
- usage 记账对象通过鸭子类型 `add` 调用，接口不匹配时静默跳过（AttributeError 被吞）。
- 只支持 mimo 与 deepseek 两家 provider，其他名称直接抛 ValueError。
