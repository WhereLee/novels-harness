# platform/scripts/compose-infra-check.sh

- sha256: cab3d15d94d50242411ddf99e4c485b57bf0f61f0ed38ef626a5b8d83c7f1cb3
- category: code
- loc: 27
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

基础设施就绪检查：按 `BTXT_INFRA_SERVICES` 指定的服务列表（默认 `mysql redis`，V2-D10 起 kafka 降为 `--profile mq` 默认不启动）拉起 compose 服务，轮询直到全部被报告为 healthy，超时则打印状态与日志并非零退出。

## 关键实现

- 启动（L4-L12）：先 `cd` 到 platform/（L4）；`services=${BTXT_INFRA_SERVICES:-"mysql redis"}`（L8，注释给出加 kafka 的用法 `BTXT_INFRA_SERVICES="mysql redis kafka"`）；`up_args=()`（L9），服务列表含 `kafka` 时追加 `--profile mq`（L10 的子串判断）；`docker compose "${up_args[@]}" up -d $services`（L12，不带 apps profile）。
- 轮询（L13-L21）：`expected=$(echo "$services" | wc -w)`（L13）；最多 60 次、每次 `sleep 2`（约 120s 上限）；每轮 `docker compose ps --format '{{.Service}}={{.Health}}' | sort`（L15），用 `grep -c '=healthy$'` 精确计数健康行（L16，行尾锚定 `=healthy$`，unhealthy 不会计入），等于服务数即打印 `infra healthy` 并 `exit 0`。
- 失败路径（L23-L26）：打印 `docker compose ps` 全量状态与指定服务最近 50 行日志，然后 stderr 输出 `infra did not become healthy`，`exit 1`。
- `set -euo pipefail`（L2）：任一步骤失败立即中止。

## 依赖与契约

依赖 docker-compose.yml 中对应服务的 healthcheck 定义：mysql 用 `mysqladmin ping`（interval 5s、retries 30、start_period 20s）、redis 用 `redis-cli ping`（retries 20）、kafka 用 `kafka-topics.sh --list`（start_period 30s）。kafka 的 profile 语义由脚本 L10 与 compose 的 `profiles: ["mq"]` 共同实现，改任一侧（服务名或 profile 名）需同步。脚本只检查基础设施，不启动 commerce-core/quota-gateway（它们位于 `apps` profile）。

## 风险与边界

- `=healthy$` 只锚定行尾：compose `--format` 输出形如 `<Service>=<Health>`，若 Health 字段出现其它以 healthy 结尾的自定义值仍会误计，但对标准 starting/unhealthy/healthy 三态是安全的。
- 服务数以 `BTXT_INFRA_SERVICES` 词数为准（L13），若传入 compose 无法识别的服务名，`up -d` 直接报错退出，属显式失败。
- L10 用子串匹配判断 kafka，无法表达"显式排除 kafka"（例如想只起 redis），传 `redis` 即可达到。
- 超时 120s 对首次拉镜像或慢磁盘 Kafka 启动可能不足；未发现其他显式风险。
