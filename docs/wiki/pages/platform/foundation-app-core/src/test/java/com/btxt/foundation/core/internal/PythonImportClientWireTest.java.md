# platform/foundation-app-core/src/test/java/com/btxt/foundation/core/internal/PythonImportClientWireTest.java

- sha256: 22ecc0769d72257701334e1f48334136be51ab44003b82f1f3f890a23b8e167d
- category: test
- loc: 49
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

`PythonImportClient` 的线上格式（wire）契约：真实发 HTTP POST 到本地桩，桩端独立复算签名并检查头部、时间窗与请求体关键字段，确保客户端不是"自签自验"。

## 关键实现

- 桩（L27-L42）：JDK `HttpServer` 随机端口，`/internal/books/import` 读取 body 与 `InternalHmacFilter.TS_HEADER/NONCE_HEADER/SIG_HEADER`，做五项联合判定后返回 200 或 401：
  - 三个头都存在且 nonce 长度 ≥16（L33-L34）；
  - `HmacSigner.verify(SECRET, "POST", "/internal/books/import", ts, nonce, body, sig)` 成立（L34-L35）；
  - 时间戳与当前时间差绝对值 ≤300 秒（L36）；
  - body 含 `"book_id":42`（L37）。
- 客户端调用（L44-L46）：`new PythonImportClient("http://127.0.0.1:"+port, SECRET)` 后 `importBook(7, 42, "a/b.txt", "sha", "书名", 9)`，断言响应含 `job-1`（L47）。六个入参中桩只显式核对 `book_id=42`，其余字段仅参与签名不参与语义断言。
- `@AfterEach stop()`（L18-L23）：非 null 时 `server.stop(0)`，避免端口泄漏。

## 依赖与契约

不启 Spring 上下文、不连库；依赖 `PythonImportClient(String baseUrl, String secret)` 构造与 `importBook(...)` 的参数顺序（bookId、pythonBookId、相对路径、sha、书名、字节数）。签名目标固定为 `POST\n/internal/books/import\n...` 且 body 参与签名，即客户端必须以 JSON 体 `book_id` 承载 Python 侧书 id。

## 风险与边界

- 断言只检查响应体含 `job-1`，200 与 401 的区分靠服务端返回状态码间接体现；若客户端忽略非 2xx，本测试仍可能绿。
- 时间窗与 nonce 长度在桩端硬编码，与生产过滤器参数是否一致未在源码中体现。
- 未覆盖 5xx、连接超时、重试与幂等重放分支。
- 桩返回体固定，未验证客户端对错误响应（如 `{"detail":...}`）的解析。
