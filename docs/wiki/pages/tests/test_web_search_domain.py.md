# tests/test_web_search_domain.py
- sha256: 9d62d139fb738f0e01cc35b2b6204e2a266d137272602bdd7212c5d0391bc674
- category: test
- loc: 109
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 WebSearcher 在 mimo 与 deepseek 两个 provider 下的原生联网搜索请求构造。
- 断言请求 URL、tools 结构、stream 开关、鉴权头与结果字段。
- 验证搜索调用的 usage 回传到外部记账容器。

## 关键实现
- `FakeResponse`（L9-L20）：上下文管理器，read() 返回 UTF-8 编码的 JSON 字节；`FakeUsage`（L23-L28）记录 add 收到的对象。
- `provider`（L31-L39）：用 SimpleNamespace 构造 name/base_url/api_key/timeout/stream_timeout/max_output_tokens。
- `test_mimo_search_uses_native_web_search`（L42-L85）：通过 monkeypatch 替换 `bookfriend.domains.web.urllib.request.urlopen`，捕获 URL 与请求体；断言 URL 以 /chat/completions 结尾、tools[0].type 为 "web_search"、stream 为 False、头部 Api-key 为 test-key；返回 brief 取自 message.content、sources 非空、web_usage.prompt_tokens=5、usage.calls[0].completion_tokens=7。
- `test_deepseek_search_uses_both_native_tools`（L88-L109）：断言 tools 类型序列恰为 ["deepseek_web_search","deepseek_read_url"]，响应无 annotations 时 sources 为空列表。

## 依赖与契约
- 被测模块：bookfriend.domains.web.WebSearcher，构造参数为 provider、模型对象与 usage 容器。
- 网络层通过 monkeypatch 字符串目标替换标准库 urllib.request.urlopen，测试不发起真实请求。
- 模型对象只需 model 属性，provider 属性集合由 SimpleNamespace 隐式定义。

## 风险与边界
- 断言硬编码 provider 专属 tool 名称与顺序、头部键名大小写（Api-key），协议调整会直接打破。
- fake_urlopen 固定签名 (request, timeout)，实现若增加参数或改用其它 HTTP 客户端即失效。
- 未覆盖超时、HTTP 错误、流式返回与 annotations 结构异常的路径。
