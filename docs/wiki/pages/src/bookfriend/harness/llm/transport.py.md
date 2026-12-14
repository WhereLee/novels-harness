# src/bookfriend/harness/llm/transport.py
- sha256: 7ae6fbfdc30efa19fdf9d2694509b97c3329fe3103aee77f7fc5b63ce656fc2f
- category: code
- loc: 230
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 定义可取消的 HTTP 流式传输抽象：HttpRequest、HttpResponse / HttpTransport 协议与 TransportError（kind 为 timeout / network / cancelled）。
- 实现基于 urllib 的 UrllibHttpTransport：连接阶段可被 CancelToken 中断，流读取按块产出并支持取消时拆连接。
- 处理 HTTPError（作为状态响应返回）与超时/网络错误的分类。

## 关键实现
- `HttpRequest`（L23-L40）：method/url/headers/body/timeout_s 必填校验，read_timeout_s 可选且须为正。
- `_StaticResponse`（L56-L68）：把 HTTPError 的 body 包装成一次性可读响应；只 yield 一次且 close 后不再产出。
- `_UrllibResponse`（L71-L112）：status 取 raw.status 或 getcode()；headers 快照为 dict；构造时通过 `cancel.add_callback(self.close)` 注册取消即关闭（L79）；`iter_bytes`（L81-L102）循环调用 read1(8192) 或 read(8192)，超时映射为 TransportError("timeout")，OSError 在已取消时映射 cancelled 否则 network；取消时抛 cancelled；finally 总是 close。
- `UrllibHttpTransport.open`（L118-L183）：先 `cancel.raise_if_cancelled`；在名为 llm-connect 的守护线程中执行 urlopen（L130-L151），主线程以 0.05s 轮询等待完成并检查取消；取消时置 abandoned 并抛 cancelled，连接线程发现 abandoned 后会关闭迟到响应；错误走 `_open_error`；成功则按 read_timeout_s 设置读超时并返回 _UrllibResponse。
- `_open_error`（L185-L210）：urllib HTTPError 转静态状态响应（含 body 与 headers）；TimeoutError / socket.timeout 与 URLError.reason 为超时的情形统一 timeout；cancel 已置位则 cancelled；其余 OSError/URLError 为 network。
- `_set_read_timeout`（L213-L220）：尽力通过 raw.fp.raw._sock.settimeout 设置空闲读超时，AttributeError/OSError 时静默放弃。

## 依赖与契约
- 依赖 `.cancel.CancelToken`（add_callback、cancelled、raise_if_cancelled）。
- 协议契约：HttpTransport.open(request, cancel) -> HttpResponse，HttpResponse 提供 status、headers、iter_bytes()、close();适配器依赖该协议注入假传输。
- 错误契约：TransportError.kind 只取 timeout / network / cancelled，供上层映射为 TIMEOUT / TRANSPORT / ABORTED。

## 风险与边界
- 取消期间连接线程可能仍在内核阻塞，open 最多每 50ms 检查一次取消，取消响应延迟与该轮询间隔相关。
- `_set_read_timeout` 依赖 urllib 内部属性链（fp.raw._sock），属性结构变化时静默失效，读超时只能依赖 socket 层默认。
- 非 HTTPError 的异常（含自定义）一律归类 network/cancelled，原始类型细节仅在异常链 cause 中保留。
