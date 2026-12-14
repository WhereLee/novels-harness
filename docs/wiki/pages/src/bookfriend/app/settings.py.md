# src/bookfriend/app/settings.py
- sha256: 6d6ce5b6cdfc5acced128bb49a2cf05ea064f1c9b9a213d39dcc88a880b22e9a
- category: code
- loc: 45
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 从环境变量读取服务运行配置，产出不可变的 `Settings` 值对象。
- 定义书库根目录、认领检查开关、内部鉴权密钥、上传上限与书籍缓存容量五个配置项。
- 为服务端模块级常量提供唯一来源，避免散落的环境变量读取。

## 关键实现
- `Settings`（L10-L16）：frozen + slots 数据类，字段为 `library_root`、`claim_check`、`internal_auth_secret`、`max_upload_bytes`、`book_cache_size`。
- `load_settings`（L19-L45）：`library_root` 取 `BOOKFRIEND_LIBRARY_ROOT`，缺省 `PROJECT_ROOT/data/library` 并 `expanduser()`（L20-L25）。
- `claim_check`（L26-L31）：取 `BOOKFRIEND_CLAIM_CHECK`，缺省 "off"，在 `1/on/true/yes` 时视为开启。
- `internal_auth_secret`（L32-L34）：取 `BOOKFRIEND_INTERNAL_AUTH_SECRET`，缺省空串并 strip。
- `book_cache_size`（L35-L38）：取 `BOOKFRIEND_BOOK_CACHE_SIZE`（缺省 8），用 `max(1, int(...))` 保证至少 1。
- `max_upload_bytes`（L43）：硬编码 `80 * 1024 * 1024`，无环境变量入口。

## 依赖与契约
- 依赖 `novel_harness.config.PROJECT_ROOT`（L7）确定默认书库位置，是 `bookfriend` 对 `novel_harness` 的一处直接耦合。
- 环境变量契约：`BOOKFRIEND_LIBRARY_ROOT`、`BOOKFRIEND_CLAIM_CHECK`、`BOOKFRIEND_INTERNAL_AUTH_SECRET`、`BOOKFRIEND_BOOK_CACHE_SIZE`。
- 调用方：`server.py` L58 执行 `settings = load_settings()`，随后把五个字段分别落到 `CLAIM_CHECK`/`LIBRARY_ROOT`/`MAX_UPLOAD_BYTES`/`INTERNAL_AUTH_SECRET`（L59-L62）与 `_book_cache_size`（L162）；`tests/test_app_composition.py` L20 亦调用。

## 风险与边界
- `int()` 转换未捕获异常（L37），非数字取值会直接让进程启动失败，且无回退默认值。
- `internal_auth_secret` 缺省为空串（L32-L34），本文件不判断是否强制校验，鉴权强度完全依赖调用方如何处理空值。
- `max_upload_bytes` 无配置项（L43），运行期无法通过环境变量调整上传上限。
- 每次调用都重新读环境变量，不做缓存；同一进程内多次调用可能得到不同配置。
