# src/bookfriend/__main__.py
- sha256: 0576f360a38afaada09a489332ab7c391ba21b13632a70e0bd4eb2afad4f9575
- category: code
- loc: 28
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 提供 `bookfriend` 命令行入口：解析主机、端口与热重载参数后启动 uvicorn。
- 以字符串导入路径 `bookfriend.server:app` 启动，使 reload 模式可用。
- 作为 `pyproject.toml` 中 `bookfriend = "bookfriend.__main__:main"` 脚本目标的实现。

## 关键实现
- `main(argv)`（L6-L24）：构造 `argparse.ArgumentParser(prog="bookfriend")`，描述为 "Book Friend web server."（L7-L10）。
- 参数：`--host` 缺省 `127.0.0.1`（L11）；`--port` 整型缺省 8000（L12）；`--reload` 为布尔开关（L13）。
- 延迟导入 uvicorn（L16），避免仅导入本模块时引入服务器依赖。
- `uvicorn.run("bookfriend.server:app", host=..., port=..., reload=...)`（L18-L23），返回后 `main` 返回 0（L24）。
- `__main__` 保护（L27-L28）：以 `SystemExit(main())` 返回退出码。

## 依赖与契约
- 依赖 argparse（L3）与第三方 uvicorn（L16 延迟导入）。
- 契约：应用对象必须是 `bookfriend/server.py` 模块级变量 `app`；使用字符串导入而非对象，是 uvicorn reload 的前提。
- 调用方式：`python -m bookfriend` 或安装后的 `bookfriend` 控制台脚本（pyproject 中定义）。
- 未读取任何环境变量；配置由 `server.py` 模块级加载（如 `load_settings()`、`compose_app()`）在导入时完成。

## 风险与边界
- `uvicorn.run` 会阻塞直到服务退出，`return 0` 只在正常关闭后执行；异常退出不会走到该返回。
- 启动阶段不做端口占用、书库目录可写性等前置检查，失败信息来自 uvicorn 或 server 导入期异常。
- `--reload` 会把应用作为子进程重新导入，模块级副作用（组合、日志、配置读取）会被重复执行。
