# platform/foundation-contract/src/test/java/com/btxt/foundation/contract/PythonLiveContractTest.java

- sha256: 9f7a6aec97badcc7a888a85baefc187db373190f637344fc1d2a1715e9351884
- category: test
- loc: 56
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

对真实 Python 进程的 C0 契约验证：Java 生成的签名须被 Python 接受（签名通过但路径不存在得 404）、篡改签名得 401、过期时间戳得 401。未设置 `BTXT_PYTHON_BASE_URL` 时整类跳过（L15-L20）。

## 关键实现

- 跳过条件 `@EnabledIfEnvironmentVariable(named = "BTXT_PYTHON_BASE_URL", matches = ".+")`（L19）：本地默认不跑，只有显式提供上游地址才执行。
- `javaSignatureAcceptedByPython`（L24-L44）三步：
  - 正确签名请求 `/api/does-not-exist?probe=1` 期望 404（L31-L33）——404 而非 401 才是"验签通过"的证据。
  - 同一目标换 nonce、签名置 64 个 `0`，期望 401（L35-L37）。
  - 时间戳回拨 1000 秒并自洽签名，期望 401（L39-L43）——证明 Python 侧有时间窗，而非只校验 HMAC。
- `send(...)`（L46-L55）：拼 `base + target`，写入 `X-Bookfriend-Timestamp/Nonce/Signature` 三个头后 GET。
- 密钥取自环境变量 `BOOKFRIEND_INTERNAL_AUTH_SECRET`（L27），与 Java 侧 `HmacSigner.sign(secret,...)` 共用同一实现。

## 依赖与契约

需要外部已启动的 Python 服务与匹配密钥两个环境变量，属跨进程、跨语言的活体契约；不启用 profile 隔离、不用容器、无 Spring 上下文。断言口径：签名有效→业务 404，签名无效→401，时间窗失效→401，即 Python 只把 401 用于鉴权失败。

## 风险与边界

- 环境变量缺失时静默跳过，CI 若未配置则完全无覆盖，且跳过不会让流水线变红。
- 依赖 Python 侧"未命中路径返回 404 且不因 HMAC 失败"的具体顺序，若中间件改 400/403 断言即碎。
- 复用同一 `now` 生成大量请求，未覆盖 nonce 重放（同一 nonce 二次使用）在 Python 侧的行为。
- 密钥为空字符串时不会提前报错，只会得到 401，失败信息不指向配置缺失。
