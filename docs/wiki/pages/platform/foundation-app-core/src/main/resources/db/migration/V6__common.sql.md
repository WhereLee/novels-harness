# platform/foundation-app-core/src/main/resources/db/migration/V6__common.sql

- sha256: 102bd59cd3133441244f7bd1597b2440d096d505888cd07c08b05d82fe1bf816
- category: config
- loc: 14
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

公共域 Flyway 迁移：建事务性发件箱表 `common_outbox`，作为「本地事务写事件、后台轮询投递」模式的持久化载体。

## 关键实现

- 结构（L1-L14）：自增主键；`aggregate_type VARCHAR(32)`、`aggregate_id BIGINT`、`event_type VARCHAR(64)`、`payload_json VARCHAR(4000)`；`status ENUM('NEW','PUBLISHED','DEAD')`（L7）；`attempts INT DEFAULT 0`、`next_attempt_at DATETIME(3) NOT NULL`（L8-L9）、`last_error VARCHAR(500)` 可空。
- 时间（L11-L12）：`created_at` 非空、`published_at` 可空。
- 扫描索引（L13）：`idx_common_outbox_pending (status, next_attempt_at)`，与轮询查询条件（status=NEW 且 next_attempt_at 到期）匹配。
- 无唯一约束：同一业务事件可被重复写入，去重责任在写入方。

## 依赖与契约

`aggregate_id` 是被引用聚合（订单/支付/批次）的主键，`aggregate_type` 区分来源，无外键。轮询节奏由 `btxt.outbox.poll-ms`（默认 2000，见 application.yml L69-L70）驱动，`FulfillmentService` 与 `FlashSaleReleaseService` 均绑定该键。重投工具 `scripts/replay_outbox.sh` 把 `DEAD` 重置为 `NEW`、`attempts=0` 并清空 `last_error`（replay_outbox.sh L19-L21），依赖本表状态语义。

## 风险与边界

- `payload_json` 上限 4000 字符，事件负载增长会直接写入失败。
- 进入 `DEAD` 的判定阈值（最大 attempts）不在 schema 中，重投脚本无次数上限保护，反复重投可能造成下游重复处理（下游需自备幂等）。
- 无分区/清理策略，表会无限增长；未发现其他显式风险。
