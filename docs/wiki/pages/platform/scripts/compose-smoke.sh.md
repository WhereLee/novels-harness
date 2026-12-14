# platform/scripts/compose-smoke.sh

- sha256: 5148a8c771e672be5e6c24668d6bd4afeb4d8e4144f3d64caa100a69d3726ee4
- category: code
- loc: 28
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

compose 端到端冒烟：经网关注册账号、上传书籍（走 `/commerce` 前缀）、列出书库，并验证匿名访问 401、上游不可用时 502。

## 关键实现

- 入口（L2-L6）：`base="${1:-http://127.0.0.1:8080}"`；用户名 `smoke<时间戳>`，口令固定 `Password123`，显示名 smoke。
- 注册（L8-L10）：`POST /api/auth/register`，用 `python3 -c` 从响应取 `accessToken`；`curl -fsS` 使非 2xx 直接失败。
- 上传（L12-L17）：临时文件内容为两行中文（`第一章\n内容`），`curl -F "file=@$tmp;filename=smoke.txt"` 携带 Bearer 打到 `/commerce/catalog/books`；`trap 'rm -f "$tmp"' EXIT` 清理临时文件。
- 列表（L19-L20）：再取 `/commerce/catalog/books`，内联断言 `data` 非空，否则 `empty library`。
- 负向用例（L22-L27）：匿名 `GET /api/harness/ping` 必须 401；带 token 同一路径必须等于 `${EXPECT_UPSTREAM:-502}`，即上游未起时网关回 502 是可接受结果。

## 依赖与契约

依赖网关三组路由契约：`/api/auth/**` 由核心应用处理、`/commerce/**` 转发到 `commerce-core:8081`、`/api/**`（非已注册前缀）转发到 Python。注册接口要求 `btxt.auth.registration-enabled=true`（application.yml 默认 true）。`EXPECT_UPSTREAM` 允许在 Python 服务存在时改成别的期望码，属脚本内唯一可调断言。

## 风险与边界

- 固定口令 `Password123` 与 `smoke<epoch>` 用户名依赖服务端口令策略与用户名长度限制，策略收紧即失败。
- 期望匿名请求返回 401 而非 403/404，网关安全链顺序变化会使脚本误报。
- 上传断言只校验“书库非空”，不校验书名/内容一致性；未发现其他显式风险。
