# platform/scripts/compose-infra-check.sh

- sha256: 789ea4e90cb5c15cb06b43ac1c45b263663833932b33c661f1409dcf1f10d439
- category: code
- loc: 19
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

基础设施就绪检查：拉起 mysql、redis、kafka 三个 compose 服务，轮询直到三者都被报告为 healthy，超时则打印状态与日志并非零退出。

## 关键实现

- 启动（L4-L6）：先 `cd` 到 platform/，再 `docker compose up -d mysql redis kafka`（不带 apps profile）。
- 轮询（L7-L14）：最多 60 次、每次 `sleep 2`（约 120s 上限）；每轮 `docker compose ps --format '{{.Service}}={{.Health}}' | sort`，用 `grep -c 'healthy'` 计数，等于 3 即打印 `infra healthy` 并 `exit 0`。
- 失败路径（L16-L19）：打印 `docker compose ps` 全量状态与三个服务最近 50 行日志，然后 stderr 输出 `infra did not become healthy`，`exit 1`。
- `set -euo pipefail`（L1）：任一步骤失败立即中止。

## 依赖与契约

依赖 docker-compose.yml 中三个服务的 healthcheck 定义：mysql 用 `mysqladmin ping`（interval 5s、retries 30、start_period 20s）、redis 用 `redis-cli ping`（retries 20）、kafka 用 `kafka-topics.sh --list`（interval 10s、retries 20、start_period 30s）。脚本只检查基础设施，不启动 commerce-core/quota-gateway（它们位于 `apps` profile）。

## 风险与边界

- `grep -c 'healthy'` 是子串匹配，`unhealthy` 也包含 `healthy`，恰好三个 unhealthy 会满足计数 3 而被误判为成功（L9）。
- `docker compose ps` 输出中的服务数为 3 是隐含前提，新增基础设施服务后判定失效。
- 超时 120s 对首次拉镜像或慢磁盘 Kafka 启动可能不足；未发现其他显式风险。
