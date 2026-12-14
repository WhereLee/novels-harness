# tests/test_logging_setup.py
- sha256: ab45ad4dc41799b8438ae1c43b435622e3f0938e98208ec76e1025b7eab3a323
- category: test
- loc: 44
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖文件日志处理器把请求 id 写入每行日志（模块 docstring 说明用于快速定位服务端问题）。
- 覆盖日志文件路径的默认值与环境变量 BOOKFRIEND_LOG_FILE 覆盖/关闭语义。

## 关键实现
- `test_file_handler_writes_request_scoped_lines`（L15-L32）：在 tmp_path/logs/bookfriend.log 上 build_file_handler，绑定请求 id "req-1234" 后写一条 info 日志；finally 中复位 request id、移除并关闭 handler。断言文件文本同时包含 "probe line" 与 "[req-1234]"（L30-L32）。
- `test_log_file_path_env_override`（L35-L44）：删除环境变量后 log_file_path() 非 None（默认开启文件日志）；设为 "0" 时返回 None；设为自定义路径时返回该 Path。
- 该用例通过 logger.propagate=False 与独立 logger 名 "bookfriend.tests.logfile" 隔离全局日志配置。

## 依赖与契约
- 被测模块：bookfriend.logging_setup 的 bind_request_id/reset_request_id/build_file_handler/log_file_path。
- 环境契约：BOOKFRIEND_LOG_FILE 未设置时启用默认日志文件；值为 "0" 表示关闭；其它值作为自定义路径。
- fixture：tmp_path 与 monkeypatch（setenv/delenv）。

## 风险与边界
- 默认分支只断言 log_file_path() 非 None，未断言具体路径，默认值变更不会被发现。
- handler 由用例手动移除与关闭，若中途断言失败可能残留 handler 影响后续日志测试。
- 仅验证单行写入与请求 id 前缀，未覆盖日志轮转、编码与多请求 id 切换。
