# tests/test_harness_v1_02a_transport.py
- sha256: 4cadfb451098004d291f7805673fe2352f07efae93a549846972f28bed1f7e50
- category: test
- loc: 290
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 用本机 127.0.0.1 随机端口的真实 HTTP 服务器验证 UrllibHttpTransport 的流式读取行为。
- 覆盖首字节在流结束前到达、流中取消可中断阻塞读取、连接阶段取消快速返回。
- 覆盖空闲超时映射 TIMEOUT 与适配器对连接取消的 ABORTED 归类。

## 关键实现
- `sse`/`responses_initial`/`responses_rest`（L27-L73）：把 Responses 事件拆成"首段（item.added + text.delta）"与"余段（item.done + completed + [DONE]）"。
- `Server`（L76-L127）：ThreadingHTTPServer（端口 0）实现 do_POST；先写首段并 first.set()，等待 release 再写余段，捕获 BrokenPipe/ConnectionReset/OSError，最后 close_connection。
- `config`/`options`（L130-L146）：LlmProviderConfig 带 stream_idle_timeout_s，可注入 CancelToken。
- `test_first_token_is_yielded_before_the_stream_completes`（L149-L162）：迭代到首个 TextDelta 即 break，此时 server.release 尚未置位，证明增量而非全量缓冲。
- `test_cancel_interrupts_a_blocked_stream`（L165-L181）：读两帧后取消 token，后续迭代抛 LlmError(ABORTED) 且耗时 < 2s。
- `SlowHeaderServer`（L184-L233）：在发送响应头前阻塞，用于模拟连接阶段挂起。
- `test_connect_phase_cancellation_returns_promptly`（L236-L260）：0.1s 定时取消后 UrllibHttpTransport().open 抛 TransportError(kind="cancelled")，耗时 < 2s。
- `test_adapter_maps_connect_cancel_to_aborted`（L263-L276）：同一场景经适配器表现为 LlmError(ABORTED)。
- `test_idle_timeout_maps_to_timeout`（L279-L290）：send_initial=False + idle=0.1 时映射 TIMEOUT，耗时 < 2s。

## 依赖与契约
- 被测模块：bookfriend.harness.llm.transport（UrllibHttpTransport/HttpRequest/TransportError）、harness.llm.adapters.OpenAIResponsesAdapter、harness.llm.config.LlmProviderConfig、harness.llm.cancel.CancelToken。
- 网络契约：本机 HTTP/1.1 + connection: close + content-type: text/event-stream；端口由内核分配，关闭时 shutdown/server_close/join 三步收尾。
- 时间契约：所有"快速返回"断言阈值 2.0s；idle 超时尚 0.1s。

## 风险与边界
- 真实套接字与线程：CI 中存在端口/防火墙/调度抖动风险；阈值 2s 较宽松但仍是时间断言。
- 未覆盖 TLS、代理、重定向、分块传输编码与 IPv6；也未验证响应体过大时的内存行为。
- handler 吞掉连接异常，连接重置仅表现为流提前结束，可能与 TIMEOUT 混淆（当前用例未覆盖该交叉场景）。
