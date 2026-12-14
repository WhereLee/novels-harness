# platform/foundation-app-core/src/main/java/com/btxt/foundation/core/internal/PythonImportClient.java

- sha256: 551521e740fde8e58178353c15e489570ba42f9245838d5f1f96c5c587bc0d1c
- category: code
- loc: 69
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

Python 书籍导入接口的内部客户端：把 upload/book 元数据以 HMAC 签名 POST 到 Python 侧 `/internal/books/import`；未配置 Python 地址或内部密钥时显式禁止调用。

## 关键实现

- 构造器（L25-L29）：`btxt.python.base-url` 缺省空串并去尾斜杠；`btxt.internal.secret` 原样保存。
- `enabled`（L31-L33）：base-url 非空才启用。
- `importBook`（L35-L64）：未启用抛 IllegalState（L37-L39）；secret 为空抛「禁止未签名调用」（L40-L42）；手工拼 JSON（upload_id/book_id/storage_path/sha256/title/owner_user_id，L43-L45，escape 见 L66-L68）。
- 签名与调用（L47-L59）：目标固定 `/internal/books/import`，POST 方法参与 canonical，nonce 为完整 UUID（L49，与网关去横线风格不同）；5 秒超时；三头复用 `InternalHmacFilter.TS/NONCE/SIG_HEADER` 常量（L54-L56）。
- 响应（L60-L63）：非 2xx 抛 IOException（含状态码），2xx 返回响应体字符串。

## 依赖与契约

依赖 `HmacSigner.sign`、`InternalHmacFilter` 头常量、JDK `HttpClient`；配置键 `btxt.python.base-url`、`btxt.internal.secret`。契约：签名 canonical 与 Python internal_auth 一致，nonce 只要求两侧同值不做格式约束（核心过滤器仅要求长度 ≥16）。

## 风险与边界

- JSON 为字符串拼接（L43-L45），字段转义仅处理反斜杠与引号，控制字符未处理。
- 消费者须自行捕获 IOException/InterruptedException；方法签名直接向外抛（L35-L36）。
- 5 秒同步超时（L53），导入失败没有重试与补偿逻辑（本文件内未见）。
