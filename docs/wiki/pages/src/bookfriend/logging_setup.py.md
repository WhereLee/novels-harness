# src/bookfriend/logging_setup.py
- sha256: 6c9607f1e64ede352c8ac2ac76836e49f46532b99f6efe1238567bb12daa07cd
- category: code
- loc: 83
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 统一 bookfriend 日志器配置：stderr 输出 + 轮转文件输出，带请求 ID 上下文。
- 以 ContextVar 保存请求 ID，并通过 Filter 注入每条日志记录的 `request_id` 字段。
- 通过环境变量控制日志文件位置、轮转上限与日志级别。

## 关键实现
- 常量（L13-L17）：`LOGGER_NAME="bookfriend"`、格式含 `%(request_id)s`（L14）、默认文件为仓库根 `logs/bookfriend.log`（L15，取 `__file__` 的 parents[2]）、20MB 单文件上限（L16）、保留 10 份（L17）。
- `_request_id`（L11）：ContextVar，默认空串。
- `new_request_id`（L20-L21）：uuid4 十六进制取前 16 位。
- `get_request_id`/`bind_request_id`/`reset_request_id`（L24-L33）：读写与令牌回滚。
- `RequestIdFilter.filter`（L36-L39）：空值以 "-" 填充后返回 True，不丢弃记录。
- `log_file_path`（L46-L53）：读 `BOOKFRIEND_LOG_FILE`；值为 0/off/false/none 时返回 None 关闭文件日志（L49-L50）；非空则展开用户目录（L51-L52）；空则用默认路径。
- `build_file_handler`（L56-L66）：建父目录、构造 `RotatingFileHandler`（utf-8，L58-L63），挂格式与 Filter（L64-L65）。
- `configure_logging`（L69-L83）：`logger.handlers` 为空才装配（L72），避免重复调用叠加 handler；stderr handler（L73-L76）、可选文件 handler（L77-L79）；级别取 `BOOKFRIEND_LOG_LEVEL`，非法值回退 INFO（L80-L81）；`propagate=False`（L82）。

## 依赖与契约
- 仅用标准库 logging/os/sys/uuid/contextvars/pathlib，无项目内依赖。
- 环境变量契约：`BOOKFRIEND_LOG_FILE`（空=默认路径，0/off/false/none=禁用）、`BOOKFRIEND_LOG_LEVEL`（logging 级别名，大小写不敏感）。
- 调用方：`bookfriend/server.py` 导入并在模块级执行 `log = configure_logging()`（L46、L64）。
- 使用方约定：日志记录须在绑定请求 ID 的作用域内，否则统一显示 "-"。

## 风险与边界
- 模块顶层无 docstring，配置语义只靠代码与函数 docstring 表达。
- 幂等性只以"logger 已有 handler"为准（L72）：若别处先挂了 handler，则文件日志与环境变量级别之外的装配被整体跳过。
- `build_file_handler` 会创建目录；只读文件系统或权限不足时抛异常，`configure_logging` 未捕获。
- 级别名非法时静默回退 INFO（L81），拼写错误不易发现。
- 默认日志路径落在源码树内（parents[2]/logs），安装为包后该位置可能不可写。
