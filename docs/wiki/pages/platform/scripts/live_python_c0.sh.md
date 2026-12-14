# platform/scripts/live_python_c0.sh

- sha256: a76f1c53a9866d0835754f3970ddc611e5dc47ed1a6b98e0360985dd0bbba30d
- category: code
- loc: 72
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

实测脚本：在 compose 已启动的前提下，临时起一个真实 Python 服务容器（开启 C0 内部验签），验证网关 `/api/**` 转发确实携带有效 HMAC 签名，并覆盖路径解码与四种 HTTP 方法的验签顺序。

## 关键实现

- 前置（L4-L13）：固定 `BASE=http://127.0.0.1:8080`；通过 `docker ps -qf name=quota-gateway` 找到网关容器，`docker inspect` 读取其环境变量，抽取 `BOOKFRIEND_INTERNAL_AUTH_SECRET` 与 `PYTHON_AI_BASE_URL`；只有上游为 `http://python-ai:8000` 才继续（L13）。
- 防覆盖（L15-L19）：若已存在名为 `python-ai` 的容器直接退出；`trap cleanup EXIT` 保证脚本退出时 `docker rm -f`。
- 启动 Python（L21-L27）：加入 `btxt-foundation_default` 网络、发布 `127.0.0.1:8099:8000`、挂载宿主机 `/root/workspace/btxt-v2` 到 `/app`，容器内 `pip install fastapi uvicorn python-multipart` 后以 `uvicorn bookfriend.server:app` 启动；使用阿里云 PyPI 镜像（L23-L24）。
- 就绪等待（L29-L37）：最多 60 次、每 2s 轮询 `/api/health` 取 200。
- 断言组（L39-L71）：直连无签名 `/api/does-not-exist` 必须 401（L61）；经网关带 token 必须 404（L62）；百分号编码路径 `%64oes-not-exist` 也 404（L63）；`/api/health` 经网关 200（L64）；POST/DELETE 允许 404/405 但禁止 401（L66-L67）；响应体不得含「鉴权失败」（L68-L69）；代理响应必须含 `request_id`（L70-L71）。

## 依赖与契约

依赖 compose 的服务名与网络名 `btxt-foundation_default`（项目名来自 docker-compose.yml L1）、网关 8080 端口，以及核心应用可注册账号（L43-L45 用 `/api/auth/register` 取 `accessToken`）。验签头约定与 `InternalHmacFilter` 的 `X-Bookfriend-*` 三头一致；`request_id` 断言绑定 Python 服务的错误响应契约。

## 风险与边界

- 硬编码宿主机挂载路径 `/root/workspace/btxt-v2`（L25），在非该路径的机器上必然失败。
- 依赖外网 PyPI 镜像安装依赖，离线环境不可用；容器内实时代码来自挂载目录而非镜像，测试的是工作区代码。
- 注册接口要求 `registration-enabled` 为 true（application.yml L58 默认 true）；未发现其他显式风险。
